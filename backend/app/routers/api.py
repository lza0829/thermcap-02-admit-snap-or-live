from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import now, row_dict, LISTEN_MODE
from app.services import thermal as th

router = APIRouter()


class WriteIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)
    # 按下前抄下的余量与档名快照：本笔裁决唯一口径，缺了拒写。
    snap_left: int
    snap_tier: str = Field(min_length=1, max_length=8)
    # 纸面记录袋名，主夹具默认余扣记2；对照夹具另袋，禁止混抄。
    record: str = Field(default="余扣记2", min_length=1, max_length=32)


class BypassIn(BaseModel):
    points: int = Field(gt=0, le=100000)
    note: str = Field(default="旁路", max_length=32)


class LoadIn(BaseModel):
    delta_c: float = 8.0


class CoolTickIn(BaseModel):
    seconds: int = 5


class RulesIn(BaseModel):
    up_celsius: float | None = None
    down_celsius: float | None = None
    cool_seconds: int | None = None
    write_cost: int | None = None
    frozen: str | None = None


class TierIn(BaseModel):
    tier: str


class BoardIn(BaseModel):
    board_id: int


class InflightIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class InflightFinishIn(BaseModel):
    id: int
    success: bool = True


@router.get("/探温")
def list_probes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM probes WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {"板芯": bid, "探头": [row_dict(r) for r in rows], "最高": th.max_probe_c(conn, bid)}


@router.get("/档位")
def get_tier():
    with db() as conn:
        bid = th.active_board_id(conn)
        return {"板芯": bid, "档位": th.get_tier(conn, bid)}


@router.post("/档位/手动")
def set_tier_manual(body: TierIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        rules = th.get_rules(conn)
        if rules and rules["frozen"] == "是":
            raise HTTPException(400, "温规已冻结，拒手动改档")
        th.set_tier(conn, bid, body.tier, "手动")
        th.refresh_verify(conn, bid)
        return {"板芯": bid, "档位": body.tier}


@router.get("/许写")
def list_writes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM write_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        kv = conn.execute(
            "SELECT key, value FROM store_kv WHERE board_id=?", (bid,)
        ).fetchall()
        return {"板芯": bid, "回执": [row_dict(r) for r in rows], "落点": [row_dict(r) for r in kv]}


@router.post("/许写")
def do_write(body: WriteIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        r = th.settle_write(conn, bid, body.payload, body.snap_left, body.snap_tier)
        conn.execute(
            "INSERT INTO write_log(board_id, payload, result, tier_seen, budget_after, at, "
            "snap_left, snap_tier, tier_after, listen, evidence) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                bid, body.payload, r["结果"], r["档位前"], r["预算余"], now(),
                r["预算前"], r["档位前"], r["档位后"], r["听法"], r["旁证"],
            ),
        )
        th.record_write_paper(conn, bid, body.record, r)
        th.add_event(
            conn, bid, "许写",
            f"{r['结果']}|{body.payload}|听{r['听法']}|前{r['预算前']}|后{r['预算余']}",
        )
        th.refresh_verify(conn, bid)
        return r


@router.get("/许写/总核")
def write_master_check():
    """余扣联调总核：写前余量、写后余量、回执成败、落点有无，四格并排。"""
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute(
            "SELECT * FROM write_log WHERE board_id=? ORDER BY id DESC LIMIT 1", (bid,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "尚无许写回执")
        return {
            "板芯": bid,
            "写前余量": row["snap_left"],
            "写后余量": row["budget_after"],
            "回执成败": row["result"],
            "落点有无": "有" if str(row["result"]).startswith("成功") else "无",
            "听法": row["listen"],
        }


@router.get("/纸面/{name}")
def get_paper(name: str):
    """纸面记录（如余扣记2）：格随库落盘，进程重开后仍可读。"""
    with db() as conn:
        bid = th.active_board_id(conn)
        cells = th.paper_cells(conn, bid, name)
        if not cells:
            raise HTTPException(404, f"纸面{name}无格")
        return {"板芯": bid, "纸面": name, "格": cells}


@router.get("/负载")
def list_load():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM load_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        return {"板芯": bid, "记录": [row_dict(r) for r in rows]}


@router.post("/负载/加压")
def load_up(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = float(body.delta_c)
        conn.execute(
            "UPDATE probes SET celsius = celsius + ?, at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "加压", delta, "成功", now()),
        )
        th.add_event(conn, bid, "加压", f"+{delta}")
        th.maybe_auto_tier(conn, bid)
        # start cool clock if heated
        cool_sec = int(th.get_rules(conn)["cool_seconds"])
        conn.execute(
            "UPDATE cool_state SET remain_sec=? WHERE board_id=?", (cool_sec, bid)
        )
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.post("/负载/卸压")
def load_down(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = abs(float(body.delta_c))
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "卸压", -delta, "成功", now()),
        )
        th.add_event(conn, bid, "卸压", f"-{delta}")
        th.maybe_auto_tier(conn, bid)
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.get("/冷却")
def get_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "冷却": row_dict(row)}


@router.post("/冷却/滴答")
def cool_tick(body: CoolTickIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        remain = max(0, int(row["remain_sec"]) - max(0, int(body.seconds)))
        conn.execute("UPDATE cool_state SET remain_sec=? WHERE board_id=?", (remain, bid))
        # also gently cool temperature
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (max(1.0, body.seconds * 0.4), now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "冷却滴答", f"剩余{remain}")
        th.refresh_verify(conn, bid)
        return {"剩余秒": remain, "档位": th.get_tier(conn, bid), "最高": th.max_probe_c(conn, bid)}


@router.get("/预算")
def get_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        return {"板芯": bid, "余量": left, "上限": cap}


@router.post("/预算/重置")
def reset_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT points_cap FROM budget WHERE board_id=?", (bid,)).fetchone()
        cap = int(row["points_cap"])
        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (cap, bid))
        th.add_event(conn, bid, "预算重置", str(cap))
        th.refresh_verify(conn, bid)
        return {"余量": cap, "上限": cap}


@router.post("/预算/旁路扣点")
def bypass_deduct(body: BypassIn):
    """旁路扣点：不经过许写裁决的侧路扣点，可把余量扣到穿零。
    已起的许写不受其否决（快照听法）；回执字数入纸面格。"""
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        left2 = left - body.points
        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (left2, bid))
        receipt = f"旁路扣点{body.points}@余{left2}"
        th.add_event(conn, bid, "旁路扣点", f"-{body.points}|{body.note}|余量{left2}")
        # 余扣旁证再记：旁路扣点回执字数入格（主夹具袋）。
        th.put_paper(conn, bid, "余扣记2", "旁路回执字数", len(receipt))
        th.refresh_verify(conn, bid)
        return {"回执": receipt, "回执字数": len(receipt), "余量": left2, "上限": cap}


@router.get("/预算/旁证")
def bypass_evidence():
    """只读旁证：看最近一笔旁路扣点与当前余量，绝不触发扣点。"""
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        row = conn.execute(
            "SELECT detail, at FROM events WHERE board_id=? AND kind='旁路扣点' "
            "ORDER BY id DESC LIMIT 1",
            (bid,),
        ).fetchone()
        return {
            "板芯": bid,
            "余量": left,
            "上限": cap,
            "最近旁路": row_dict(row) if row else None,
        }


@router.get("/板芯")
def list_boards():
    with db() as conn:
        rows = conn.execute("SELECT * FROM boards ORDER BY id").fetchall()
        return {"板芯": [row_dict(r) for r in rows]}


@router.post("/板芯/切换")
def switch_board(body: BoardIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "板芯不存在")
        conn.execute("UPDATE boards SET active='否'")
        conn.execute("UPDATE boards SET active='是' WHERE id=?", (body.board_id,))
        th.add_event(conn, body.board_id, "切板芯", "")
        th.refresh_verify(conn, body.board_id)
        return {"当前": body.board_id}


@router.get("/温规")
def get_rules():
    with db() as conn:
        return {"温规": row_dict(th.get_rules(conn))}


@router.post("/温规")
def set_rules(body: RulesIn):
    with db() as conn:
        cur = th.get_rules(conn)
        if cur and cur["frozen"] == "是" and body.frozen != "否":
            # allow unfreeze
            if body.up_celsius is not None or body.down_celsius is not None or body.cool_seconds is not None or body.write_cost is not None:
                raise HTTPException(400, "冻结中拒改阈值")
        fields = []
        vals = []
        for k in ("up_celsius", "down_celsius", "cool_seconds", "write_cost", "frozen"):
            v = getattr(body, k)
            if v is not None:
                fields.append(f"{k}=?")
                vals.append(v)
        if not fields:
            raise HTTPException(400, "无改动")
        conn.execute(f"UPDATE rules SET {', '.join(fields)} WHERE id=1", vals)
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "改温规", ",".join(fields))
        th.refresh_verify(conn, bid)
        return {"温规": row_dict(th.get_rules(conn))}


@router.get("/烫迹")
def list_events():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM events WHERE board_id=? ORDER BY id DESC LIMIT 50", (bid,)
        ).fetchall()
        return {"板芯": bid, "事件": [row_dict(r) for r in rows]}


@router.get("/半烫")
def list_inflight():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? ORDER BY id DESC", (bid,)
        ).fetchall()
        return {"板芯": bid, "在途": [row_dict(r) for r in rows]}


@router.post("/半烫/开始")
def inflight_start(body: InflightIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        tier = th.get_tier(conn, bid)
        left, _cap = th.get_budget(conn, bid)
        cur = conn.execute(
            "SELECT id FROM inflight WHERE board_id=? AND state='在途' LIMIT 1", (bid,)
        ).fetchone()
        if cur:
            raise HTTPException(400, "已有半烫在途")
        # 起烫即钉死快照：余量与档名抄进在途行，收口只准听这一侧。
        conn.execute(
            "INSERT INTO inflight(board_id, payload, state, tier_at_start, at, snap_left, listen) "
            "VALUES (?,?,?,?,?,?,?)",
            (bid, body.payload, "在途", tier, now(), left, LISTEN_MODE),
        )
        th.add_event(conn, bid, "半烫开始", f"{body.payload}|听{LISTEN_MODE}|前{left}")
        th.refresh_verify(conn, bid)
        row = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? AND state='在途'", (bid,)
        ).fetchone()
        return row_dict(row)


@router.post("/半烫/收口")
def inflight_finish(body: InflightFinishIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM inflight WHERE id=?", (body.id,)).fetchone()
        if not row or row["board_id"] != bid:
            raise HTTPException(404, "半烫行不存在")
        if row["state"] != "在途":
            raise HTTPException(400, "非在途")
        tier_now = th.get_tier(conn, bid)
        if body.success:
            # 与许写同一听法：只按起烫钉死的快照裁决，旁路扣穿不否决。
            r = th.settle_write(conn, bid, row["payload"], row["snap_left"], row["tier_at_start"])
            if r["结果"] == "成功":
                state = "成功收口"
            else:
                state = "失败收口"
            detail = (
                f"{r['结果']}|听{r['听法']}|起档{row['tier_at_start']}|现档{tier_now}"
                f"|前{r['预算前']}|后{r['预算余']}"
            )
            evidence = r["旁证"]
        else:
            # 半截失败回退：不扣点、不改落点，预算落点同回按前。
            state = "回退"
            detail = "主动失败"
            evidence = None
        conn.execute(
            "UPDATE inflight SET state=?, evidence=COALESCE(?, evidence) WHERE id=?",
            (state, evidence, body.id),
        )
        th.add_event(conn, bid, "半烫收口", f"{state}|{detail}")
        th.refresh_verify(conn, bid)
        return {"状态": state, "说明": detail, "现档": tier_now, "听法": LISTEN_MODE}


@router.get("/烫核")
def get_verify():
    with db() as conn:
        bid = th.active_board_id(conn)
        th.refresh_verify(conn, bid)
        rows = conn.execute(
            "SELECT * FROM verify_proj WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {
            "板芯": bid,
            "投影": [row_dict(r) for r in rows],
            "档位": th.get_tier(conn, bid),
            "最高": th.max_probe_c(conn, bid),
            "预算": th.get_budget(conn, bid),
        }


@router.get("/急冷")
def get_force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "急冷": row_dict(row)}


@router.post("/急冷")
def force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        conn.execute(
            "UPDATE cool_state SET remain_sec=0, forced='是', fan='强风' WHERE board_id=?",
            (bid,),
        )
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - 20.0), at=? WHERE board_id=? AND alive='是'",
            (now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "急冷", "强风")
        th.refresh_verify(conn, bid)
        return {
            "最高": th.max_probe_c(conn, bid),
            "档位": th.get_tier(conn, bid),
            "冷却": row_dict(
                conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
            ),
        }
