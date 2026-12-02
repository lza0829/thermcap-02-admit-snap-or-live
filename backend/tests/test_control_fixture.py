"""另袋对照夹具：够余2甲（余量仍够，无旁路扣穿）。

与主夹具（余扣记2 / 许写中途余量扣穿）分袋存放，禁止混抄：
对照写走自己的纸面袋，不得冒充扣穿，也不得污染主夹具的格。
"""
from __future__ import annotations

WRITE_COST = 5


def test_enough_margin_control_never_fakes_through_zero(client):
    left = client.get("/api/预算").json()["余量"]
    tier = client.get("/api/档位").json()["档位"]
    assert left >= WRITE_COST
    # 无旁路扣点，余量全程够：对照夹具不得冒充扣穿
    r = client.post(
        "/api/许写",
        json={
            "payload": "够余2甲",
            "snap_left": left,
            "snap_tier": tier,
            "record": "够余对照",
        },
    ).json()
    assert r["结果"] == "成功"
    assert r["预算余"] == left - WRITE_COST > 0  # 未穿零
    assert r["听法"] == "快照"  # 对照也不许翻听
    # 对照纸面另袋：穿零差只是写费，不是扣穿
    paper = client.get("/api/纸面/够余对照").json()["格"]
    assert paper["写前余量"] == str(left)
    assert paper["写后余量"] == str(left - WRITE_COST)
    assert paper["穿零差"] == str(-WRITE_COST)
    # 主夹具袋未被混抄：本用例没跑主流程，余扣记2应无格
    assert client.get("/api/纸面/余扣记2").status_code == 404


def test_control_and_main_bags_stay_separate(client):
    """主夹具跑过后，对照夹具另袋再跑：两袋各自可读，互不覆盖。"""
    left = client.get("/api/预算").json()["余量"]
    tier = client.get("/api/档位").json()["档位"]
    client.post("/api/预算/旁路扣点", json={"points": 41})
    client.post(
        "/api/许写",
        json={"payload": "余扣乙", "snap_left": left, "snap_tier": tier},
    )
    main_paper = client.get("/api/纸面/余扣记2").json()["格"]
    assert main_paper["写后余量"] == "-6"
    # 对照夹具另袋：重置后余量够，正常写
    client.post("/api/预算/重置")
    left2 = client.get("/api/预算").json()["余量"]
    client.post(
        "/api/许写",
        json={
            "payload": "够余2甲",
            "snap_left": left2,
            "snap_tier": client.get("/api/档位").json()["档位"],
            "record": "够余对照",
        },
    )
    ctrl_paper = client.get("/api/纸面/够余对照").json()["格"]
    assert ctrl_paper["穿零差"] == str(-WRITE_COST)
    # 主夹具格仍可读，未被对照带走
    again = client.get("/api/纸面/余扣记2").json()["格"]
    assert again == main_paper
