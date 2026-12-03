# -*- coding: utf-8 -*-
"""阶段3扣分互斥与区间合理化回归测试：互斥/单调/上下限。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import compute_deductions, load_params  # noqa: E402
from app.scoring import Metrics, total_score  # noqa: E402

PARAMS = load_params(refresh=True)


def _m(**kw):
    base = dict(symbol="000000", name="测试", industry="", close=10.0)
    base.update(kw)
    return Metrics(**base)


def _ded_points(m, label):
    return [p for l, p in compute_deductions(m, PARAMS) if l == label]


def test_div_yoy_heavier_for_worse():
    # 更差给更重扣分：减息(<-30) -10 重于 零增长(-30~0) -6
    assert _ded_points(_m(div_yoy=-40), "减息") == [-10]
    assert _ded_points(_m(div_yoy=-15), "零增长") == [-6]


def test_div_yoy_exclusive_no_double_deduct():
    # 同一字段（div_yoy）扣分互斥：任意取值只命中一档
    for v in (-50, -31, -30, -15, 0, 5):
        m = _m(div_yoy=v)
        assert len(compute_deductions(m, PARAMS)) <= 1


def test_boundary_minus_30_in_zero_growth():
    # 区间边界：-30 落在 零增长 [-30,0]，不落 减息 <-30
    assert _ded_points(_m(div_yoy=-30), "零增长") == [-6]
    assert _ded_points(_m(div_yoy=-30), "减息") == []


def test_deduct_cap_clamps():
    # 构造多扣分合计 -28 → 封顶 -20（deduct_cap=20），附 扣分上限 调整项
    m = _m(div_yoy=-40, np_yoy=-5, div_gap_count=1, debt_ratio=80)
    out = total_score(m, PARAMS)
    ded_sum = sum(v for _, v in out["deductions"])
    assert ded_sum == -20
    assert any(l == "扣分上限" for l, _ in out["deductions"])


def test_deduct_cap_zero_unlimited():
    # deduct_cap=0 → 不封顶
    p = copy.deepcopy(PARAMS)
    p["deduct_cap"] = 0
    m = _m(div_yoy=-40, np_yoy=-5, div_gap_count=1, debt_ratio=80)
    out = total_score(m, p)
    assert sum(v for _, v in out["deductions"]) == -28
