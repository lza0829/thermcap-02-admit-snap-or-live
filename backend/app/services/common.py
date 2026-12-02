from __future__ import annotations
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row_dict(row) -> dict:
    return dict(row) if row is not None else {}


TIERS = ("全速", "降频", "只读", "停写")

# 许写中途余量扣穿：全系统只听一种口径。
# "快照" = 按下提交瞬间抄下的余量与档名钉死为本笔裁决口径；
# 收口期间旁路再扣点（哪怕扣到穿零）不得否决这笔已起的许写。
# 连续两笔、主夹具与对照夹具、许写与半烫，全部只认这一个听法，不得翻听。
LISTEN_MODE = "快照"

# 可写档：快照档名落在此集合才放行写。
WRITABLE_TIERS = ("全速", "降频")
