"""主夹具：许写中途余量扣穿（听按下前余量快照，全系统只此一种听法）。

口径：按下前抄余量与档名钉死为快照；许写中途旁路扣点把余量扣穿，
不得否决这笔已起的许写；成功落点按快照放行，点数从最新余量实扣（可为负）。
"""
from __future__ import annotations

import sqlite3

WRITE_COST = 5  # 种子温规 write_cost


def _snap(client):
    b = client.get("/api/预算").json()
    t = client.get("/api/档位").json()
    return b["余量"], t["档位"]


def _write(client, payload="余扣乙", snap_left=None, snap_tier="降频", record="余扣记2"):
    return client.post(
        "/api/许写",
        json={"payload": payload, "snap_left": snap_left, "snap_tier": snap_tier, "record": record},
    )


def test_joint_flow_pages_order(client):
    """联调页序：预算 → 许写(抄快照) → 旁路扣点 → 许写(提交) → 预算 → 烫迹烫核。"""
    # 档位页：主芯已是降频
    assert client.get("/api/档位").json()["档位"] == "降频"
    # 预算页：余量仍够许写余扣乙一笔
    left, tier = _snap(client)
    assert left == 40 and left >= WRITE_COST
    # 许写页按下提交的同一拍：旁路一笔扣点把余量扣到穿零
    by = client.post("/api/预算/旁路扣点", json={"points": 41}).json()
    assert by["余量"] == -1
    assert len(by["回执"]) != len("余扣乙"), "旁路扣点回执字数须与余扣乙不同长"
    # 本笔裁决只听按下前快照：穿零不否决，成功落点
    r = _write(client, snap_left=left, snap_tier=tier).json()
    assert r["结果"] == "成功"
    assert r["听法"] == "快照"
    assert r["预算前"] == 40 and r["预算余"] == -6  # 40 - 41 旁路 - 5 写费
    assert r["档位前"] == "降频" and r["档位后"] == "降频"
    assert "旁证2甲" in r["旁证"], "红线：穿零成功落点必须有快照听法旁证"
    # 预算页再读：写前写后同屏对拍
    assert client.get("/api/预算").json()["余量"] == -6
    # 余扣联调总核：写前余量、写后余量、回执成败、落点有无，四格并排
    mc = client.get("/api/许写/总核").json()
    assert mc["写前余量"] == 40
    assert mc["写后余量"] == -6
    assert mc["回执成败"] == "成功"
    assert mc["落点有无"] == "有"
    assert mc["听法"] == "快照"
    # 落点仍在
    got = client.get("/api/许写").json()
    assert next(row["value"] for row in got["落点"] if row["key"] == "样本") == "余扣乙"
    # 纸面余扣记2：写前余量、写后余量、旁证2甲三格不得缺，末格只抄穿零差
    paper = client.get("/api/纸面/余扣记2").json()["格"]
    assert paper["写前余量"] == "40"
    assert paper["写后余量"] == "-6"
    assert "旁证2甲" in paper["旁证2甲"]
    assert paper["穿零差"] == str(-6 - 40)
    assert paper["旁路回执字数"] == str(by["回执字数"])
    # 烫迹：旁证只跟所听一侧，没有两套成功数字
    kinds = [e["kind"] for e in client.get("/api/烫迹").json()["事件"]]
    assert "旁路扣点" in kinds and "许写" in kinds
    write_evt = next(e for e in client.get("/api/烫迹").json()["事件"] if e["kind"] == "许写")
    assert "听快照" in write_evt["detail"] and "前40" in write_evt["detail"]
    # 烫核：投影与余量口径一致
    v = client.get("/api/烫核").json()
    assert list(v["预算"]) == [-6, 100]
    assert "预算=-6/100" in v["投影"][0]["projection"]
    # 探温收尾可读
    assert client.get("/api/探温").json()["最高"] > 0


def test_snapshot_write_not_vetoed_by_through_zero(client):
    """红线对照：写后余量已穿零仍成功落点——只因有快照听法旁证，不算错账。"""
    left, tier = _snap(client)
    client.post("/api/预算/旁路扣点", json={"points": 45})
    assert client.get("/api/预算").json()["余量"] == -5  # 已穿零
    r = _write(client, snap_left=left, snap_tier=tier).json()
    assert r["结果"] == "成功" and r["预算余"] == -10
    assert r["听法"] == "快照" and r["旁证"]


def test_two_consecutive_writes_never_flip_listen(client):
    """连续两笔中途扣穿：第二笔不得改听最新余量。"""
    left, tier = _snap(client)
    client.post("/api/预算/旁路扣点", json={"points": 38})  # 40 → 2，不够写费
    r1 = _write(client, snap_left=left, snap_tier=tier).json()
    assert r1["结果"] == "成功" and r1["预算余"] == -3
    client.post("/api/预算/重置")
    left2, tier2 = _snap(client)
    client.post("/api/预算/旁路扣点", json={"points": left2 + 1})  # 扣到 -1，穿零
    r2 = _write(client, snap_left=left2, snap_tier=tier2).json()
    # 若第二笔改听最新余量必失败；不得翻听，仍按快照成功
    assert r2["结果"] == "成功" and r2["预算余"] == -1 - WRITE_COST
    assert r1["听法"] == r2["听法"] == "快照"


def test_snapshot_insufficient_fails_clean(client):
    """快照本身不够：按快照失败，不动余量、不改落点（不是被新余量否决）。"""
    _write(client, payload="余扣乙", snap_left=40, snap_tier="降频")
    before = client.get("/api/预算").json()["余量"]
    r = _write(client, payload="余扣丙", snap_left=3, snap_tier="降频").json()
    assert r["结果"] == "失败:预算不足"
    assert r["落点"] == "无"
    assert client.get("/api/预算").json()["余量"] == before
    kv = client.get("/api/许写").json()["落点"]
    assert next(row["value"] for row in kv if row["key"] == "样本") == "余扣乙"


def test_tier_change_midflight_keeps_snapshot_caliber(client):
    """写前档名拓印与写后档名拓印并排；档名变化不得偷偷改听余量口径。"""
    left, tier = _snap(client)
    client.post("/api/档位/手动", json={"tier": "只读"})
    r = _write(client, snap_left=left, snap_tier=tier).json()
    assert r["结果"] == "成功"  # 只听按下前快照，现档只读不改口径
    assert r["档位前"] == "降频" and r["档位后"] == "只读"
    assert r["预算余"] == 35


def test_inflight_through_zero_same_listen_and_abort_rollback(client):
    """水位余扣半2掐在许写未收口：同一听法收口；半截失败回退，预算落点同回按前。"""
    started = client.post("/api/半烫/开始", json={"payload": "余扣半2"}).json()
    assert started["snap_left"] == 40 and started["listen"] == "快照"
    client.post("/api/预算/旁路扣点", json={"points": 41})  # 未收口期间扣穿
    fin = client.post("/api/半烫/收口", json={"id": started["id"], "success": True}).json()
    assert fin["状态"] == "成功收口" and fin["听法"] == "快照"
    assert client.get("/api/预算").json()["余量"] == -6
    kv = client.get("/api/许写").json()["落点"]
    assert next(row["value"] for row in kv if row["key"] == "样本") == "余扣半2"
    # 半截失败回退：不扣点、不改落点
    again = client.post("/api/半烫/开始", json={"payload": "余扣半2"}).json()
    back = client.post("/api/半烫/收口", json={"id": again["id"], "success": False}).json()
    assert back["状态"] == "回退"
    assert client.get("/api/预算").json()["余量"] == -6
    kv = client.get("/api/许写").json()["落点"]
    assert next(row["value"] for row in kv if row["key"] == "样本") == "余扣半2"


def test_secondary_board_budget_not_dragged(client):
    """副芯预算不被带走：主芯扣穿，副芯旁读差记作〇。"""
    left, tier = _snap(client)
    client.post("/api/预算/旁路扣点", json={"points": 41})
    _write(client, snap_left=left, snap_tier=tier)
    client.post("/api/板芯/切换", json={"board_id": 2})
    sub = client.get("/api/预算").json()
    assert sub["余量"] == 100 and sub["上限"] == 100  # 旁读差 = 〇
    client.post("/api/板芯/切换", json={"board_id": 1})
    assert client.get("/api/预算").json()["余量"] == -6


def test_readonly_evidence_triggers_no_deduction(client):
    """只读旁证不触发扣点：旁证、烫核、烫迹、探温、许写列表全是只读。"""
    client.post("/api/预算/旁路扣点", json={"points": 10})
    before = client.get("/api/预算").json()["余量"]
    evi = client.get("/api/预算/旁证").json()
    assert evi["最近旁路"] and evi["余量"] == before
    for path in ("/api/烫核", "/api/烫迹", "/api/探温", "/api/许写", "/api/预算/旁证"):
        client.get(path)
    assert client.get("/api/预算").json()["余量"] == before


def test_heating_never_fakes_through_zero(client):
    """禁止用探温中途抬温冒充余量扣穿：加压不动预算，裁决不受影响。"""
    left, tier = _snap(client)
    client.post("/api/负载/加压", json={"delta_c": 8.0})
    assert client.get("/api/预算").json()["余量"] == left
    r = _write(client, snap_left=left, snap_tier=tier).json()
    assert r["结果"] == "成功" and r["预算余"] == left - WRITE_COST


def test_missing_snapshot_rejected(client):
    """缺按下前快照（关键读数）：未写先拒。"""
    res = client.post("/api/许写", json={"payload": "余扣乙"})
    assert res.status_code == 422
    assert client.get("/api/预算").json()["余量"] == 40


def test_paper_and_landing_survive_reopen(client, db_path):
    """进程重开后余扣记2仍可读，落点与余量口径仍在。"""
    left, tier = _snap(client)
    client.post("/api/预算/旁路扣点", json={"points": 41})
    _write(client, snap_left=left, snap_tier=tier)
    # 模拟重开：换一个全新客户端，同一份库文件
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as again:
        paper = again.get("/api/纸面/余扣记2").json()["格"]
        assert paper["写前余量"] == "40"
        assert paper["写后余量"] == "-6"
        assert "旁证2甲" in paper["旁证2甲"]
        assert again.get("/api/预算").json()["余量"] == -6
        kv = again.get("/api/许写").json()["落点"]
        assert next(row["value"] for row in kv if row["key"] == "样本") == "余扣乙"
    # 直读库文件兜底：格确实落盘，不是内存假象
    conn = sqlite3.connect(db_path)
    try:
        rows = dict(
            conn.execute(
                "SELECT cell, value FROM paper WHERE name='余扣记2'"
            ).fetchall()
        )
    finally:
        conn.close()
    assert rows["写前余量"] == "40" and rows["写后余量"] == "-6"
