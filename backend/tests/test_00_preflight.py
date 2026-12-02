"""对拍先红：缺关键控件时，未写前先红。

许写钮、预算余量读数、写前/写后余量同屏格、旁路扣点控件，
缺任何一个，联调不许开跑，直接红。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "frontend" / "src" / "pages"


def _read(name: str) -> str:
    p = PAGES / name
    assert p.exists(), f"缺页面文件 {name}，对拍先红"
    return p.read_text(encoding="utf-8")


def test_admit_page_has_write_button_and_same_screen_cells():
    src = _read("Admit.jsx")
    assert "申请许写" in src, "缺许写钮，对拍先红"
    assert 'data-testid="admit-submit"' in src, "许写钮缺 testid，对拍先红"
    # 写前余量与写后余量必须同屏，不得隔页靠记忆对拍
    assert 'data-testid="snap-left"' in src, "缺写前余量格，对拍先红"
    assert 'data-testid="left-after"' in src, "缺写后余量格，对拍先红"
    assert 'data-testid="listen-mode"' in src, "缺听法格，对拍先红"


def test_budget_page_has_margin_reading_and_bypass_control():
    src = _read("Budget.jsx")
    assert 'data-testid="budget-left"' in src, "缺预算余量读数，对拍先红"
    assert 'data-testid="bypass-submit"' in src, "缺旁路扣点控件，对拍先红"


def test_half_page_shows_start_snapshot():
    src = _read("Half.jsx")
    assert "起余量" in src, "半烫缺起余量列，对拍先红"


def test_fixture_name_lengths_differ():
    # 旁证串旁证2甲长度须与余扣乙不同（夹具命名约束）
    assert len("旁证2甲") != len("余扣乙")
