# -*- coding: utf-8 -*-
"""阶段3任务5回归测试：PB 低位加分阻断原因标记（不静默）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import load_params  # noqa: E402
from app.scoring import (  # noqa: E402
    Metrics, fundamentals_sound, pb_bonus_block_reason, pb_percentile_bonus)

PARAMS = load_params(refresh=True)


def test_blocked_roe_low():
    # ROE 低于阈值 → 阻断并给出原因
    reason = pb_bonus_block_reason(0.05, 5.0, 5.0, 1.2, None, PARAMS)
    assert reason == "ROE低于阈值或缺失"
    # 加分同时为 0（条件化生效）
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0, pb_percentile=0.05,
                roe_3y=5.0, div_yoy=5.0, coverage_ocf=1.2)
    assert pb_percentile_bonus(m, PARAMS) == 0


def test_blocked_dividend_cut():
    reason = pb_bonus_block_reason(0.05, 12.0, -20.0, 1.2, None, PARAMS)
    assert reason == "分红下降"


def test_blocked_coverage_broken():
    reason = pb_bonus_block_reason(0.05, 12.0, 5.0, 0.5, None, PARAMS)
    assert reason == "覆盖失守"


def test_not_blocked_when_sound():
    # 基本面未恶化 → 不阻断
    assert pb_bonus_block_reason(0.05, 12.0, 5.0, 1.2, None, PARAMS) is None


def test_high_or_missing_position_no_reason():
    # 位置高/缺失 → 无阻断原因（缺失降级，不静默报错）
    assert pb_bonus_block_reason(0.5, 5.0, -20.0, None, None, PARAMS) is None
    assert pb_bonus_block_reason(None, 5.0, -20.0, None, None, PARAMS) is None


def test_fundamentals_sound_scalar_consistent():
    # 标量版与 Metrics 版一致
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0, roe_3y=12.0,
                div_yoy=5.0, coverage_ocf=1.2)
    assert fundamentals_sound(m.roe_3y, m.div_yoy, m.coverage_ocf,
                              m.coverage_fcf, PARAMS) is True
