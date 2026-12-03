# -*- coding: utf-8 -*-
"""阶段5复盘回归测试：近似出池原因分类（exit_reason_basis 标记）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from review_history import classify_exit_reason, track_exits  # noqa: E402


def test_exit_reason_still_in_pool():
    assert classify_exit_reason("攒股池", True) == "still_in_pool"


def test_exit_reason_near_miss():
    # "差一点·等达标" → 硬门槛未全过的近似
    assert classify_exit_reason("差一点·等达标", True) == "value_gate_near_miss"


def test_exit_reason_screen_fail():
    assert classify_exit_reason("未入池", True) == "screen_or_gate_fail"


def test_exit_reason_out_of_universe():
    assert classify_exit_reason(None, False) == "out_of_universe"


def test_track_exits_marks_approx():
    snaps = [
        ("2026-11-01", {"600000": {"pool": "攒股池"}, "600036": {"pool": "攒股池"}}),
        ("2026-11-02", {"600000": {"pool": "差一点·等达标"}, "600036": {"pool": "攒股池"}}),
    ]
    exits = track_exits(snaps)
    assert exits["600000"]["exit_date"] == "2026-11-02"
    assert exits["600000"]["exit_reason"] == "value_gate_near_miss"
    assert exits["600000"]["exit_reason_basis"] == "approx_recalc"
    assert exits["600036"]["exit_date"] is None
    assert exits["600036"]["exit_reason_basis"] == "in_pool"
