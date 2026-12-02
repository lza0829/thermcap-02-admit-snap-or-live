from __future__ import annotations
import sqlite3
from app.services.common import TIERS, LISTEN_MODE, WRITABLE_TIERS, now


def active_board_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM boards WHERE active='是' LIMIT 1").fetchone()
    if not row:
        raise RuntimeError("无活动板芯")
    return int(row["id"])


def get_tier(conn: sqlite3.Connection, board_id: int) -> str:
    row = conn.execute("SELECT tier FROM tier_state WHERE board_id=?", (board_id,)).fetchone()
    return row["tier"] if row else "全速"


def get_budget(conn: sqlite3.Connection, board_id: int) -> tuple[int, int]:
    row = conn.execute("SELECT points_left, points_cap FROM budget WHERE board_id=?", (board_id,)).fetchone()
    return (int(row["points_left"]), int(row["points_cap"])) if row else (0, 0)


def get_rules(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM rules WHERE id=1").fetchone()


def max_probe_c(conn: sqlite3.Connection, board_id: int) -> float:
    row = conn.execute(
        "SELECT MAX(celsius) AS c FROM probes WHERE board_id=? AND alive='是'",
        (board_id,),
    ).fetchone()
    return float(row["c"] or 0.0)


def add_event(conn: sqlite3.Connection, board_id: int, kind: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO events(board_id, kind, detail, at) VALUES (?,?,?,?)",
        (board_id, kind, detail, now()),
    )


def set_tier(conn: sqlite3.Connection, board_id: int, tier: str, detail: str) -> None:
    if tier not in TIERS:
        raise ValueError("未知档位")
    conn.execute(
        "INSERT INTO tier_state(board_id, tier, at) VALUES (?,?,?) "
        "ON CONFLICT(board_id) DO UPDATE SET tier=excluded.tier, at=excluded.at",
        (board_id, tier, now()),
    )
    add_event(conn, board_id, "改档", f"{tier}|{detail}")


def refresh_verify(conn: sqlite3.Connection, board_id: int) -> None:
    tier = get_tier(conn, board_id)
    left, cap = get_budget(conn, board_id)
    c = max_probe_c(conn, board_id)
    cool = conn.execute("SELECT remain_sec, forced, fan FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
    proj = f"档位={tier};探温最高={c:.1f};预算={left}/{cap};冷却秒={cool['remain_sec'] if cool else 0};急冷={cool['forced'] if cool else '否'}"
    conn.execute("DELETE FROM verify_proj WHERE board_id=?", (board_id,))
    conn.execute(
        "INSERT INTO verify_proj(board_id, kind, projection, at) VALUES (?,?,?,?)",
        (board_id, "综合", proj, now()),
    )


def maybe_auto_tier(conn: sqlite3.Connection, board_id: int) -> None:
    rules = get_rules(conn)
    if rules and rules["frozen"] == "是":
        return
    c = max_probe_c(conn, board_id)
    cur = get_tier(conn, board_id)
    up = float(rules["up_celsius"])
    down = float(rules["down_celsius"])
    # simple ladder by temperature
    if c >= up + 15 and cur != "停写":
        set_tier(conn, board_id, "停写", f"高温{c:.1f}")
    elif c >= up + 5 and cur in ("全速", "降频"):
        set_tier(conn, board_id, "只读", f"高温{c:.1f}")
    elif c >= up and cur == "全速":
        set_tier(conn, board_id, "降频", f"过阈{c:.1f}")
    elif c <= down and cur != "全速":
        cool = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
        if cool and int(cool["remain_sec"]) <= 0:
            set_tier(conn, board_id, "全速", f"冷却后{c:.1f}")


# ---------- 许写中途余量扣穿：快照听法 ----------

def write_cost(conn: sqlite3.Connection) -> int:
    rules = get_rules(conn)
    return int(rules["write_cost"]) if rules else 5


def settle_write(
    conn: sqlite3.Connection,
    board_id: int,
    payload: str,
    snap_left: int,
    snap_tier: str,
) -> dict:
    """按按下前抄下的余量快照裁决一笔写（唯一听法，不得翻听）。

    口径：成败只看按下瞬间钉死的 snap_left / snap_tier；
    收口期间旁路扣点把余量扣到穿零，也不得否决这笔已起的许写。
    成功时点数从最新余量实扣（允许穿零为负），落点与回执只记快照一侧的数。
    """
    cost = write_cost(conn)
    tier_now = get_tier(conn, board_id)
    left_now, _cap = get_budget(conn, board_id)
    landed = False
    if snap_tier == "停写":
        result = "失败:停写档"
    elif snap_tier == "只读":
        result = "失败:只读档拒写"
    elif snap_tier not in WRITABLE_TIERS:
        result = f"失败:快照档{snap_tier}不可写"
    elif snap_left < cost:
        result = "失败:预算不足"
    else:
        left_now = left_now - cost
        conn.execute(
            "UPDATE budget SET points_left=? WHERE board_id=?", (left_now, board_id)
        )
        conn.execute(
            "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
            "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
            (board_id, "样本", payload),
        )
        result = "成功"
        landed = True
    evidence = (
        f"旁证2甲|听{LISTEN_MODE}|前{snap_left}|后{left_now}"
        f"|档{snap_tier}>{tier_now}"
    )
    return {
        "结果": result,
        "落点": "有" if landed else "无",
        "听法": LISTEN_MODE,
        "旁证": evidence,
        "档位": tier_now,
        "档位前": snap_tier,
        "档位后": tier_now,
        "预算前": snap_left,
        "预算余": left_now,
        "写费": cost,
    }


def put_paper(conn: sqlite3.Connection, board_id: int, name: str, cell: str, value) -> None:
    conn.execute(
        "INSERT INTO paper(board_id, name, cell, value, at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(board_id, name, cell) DO UPDATE SET value=excluded.value, at=excluded.at",
        (board_id, name, cell, str(value), now()),
    )


def paper_cells(conn: sqlite3.Connection, board_id: int, name: str) -> dict:
    rows = conn.execute(
        "SELECT cell, value FROM paper WHERE board_id=? AND name=? ORDER BY cell",
        (board_id, name),
    ).fetchall()
    return {r["cell"]: r["value"] for r in rows}


def record_write_paper(
    conn: sqlite3.Connection,
    board_id: int,
    name: str,
    receipt: dict,
) -> None:
    """余扣记2 纸面格：第一格写前余量、第二格写后余量、第三格旁证2甲、
    最后一格只抄穿零前后余量差（不复述总核四格原文）。"""
    put_paper(conn, board_id, name, "写前余量", receipt["预算前"])
    put_paper(conn, board_id, name, "写后余量", receipt["预算余"])
    put_paper(conn, board_id, name, "旁证2甲", receipt["旁证"])
    put_paper(conn, board_id, name, "穿零差", receipt["预算余"] - receipt["预算前"])
