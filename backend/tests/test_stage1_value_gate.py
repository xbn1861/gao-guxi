# -*- coding: utf-8 -*-
"""阶段1价值白马硬门槛回归测试：可持续股息率、疑似特别分红标记。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import classifier, cleaner  # noqa: E402
from app.scoring import Metrics  # noqa: E402
from app.snapshot import _value_gate_pass  # noqa: E402

VG = {"enabled": True, "cont_div_min": 10, "yield_min": 4.0,
      "sustainable_yield_min": 4.0, "payout_min": 30, "payout_max": 70}


def _div_df(per_share_by_year):
    rows = [{"报告期": f"{fy}-06-30", "每股股利": v} for fy, v in per_share_by_year.items()]
    return pd.DataFrame(rows)


def test_div_per_share_stats_median_min():
    df = _div_df({2023: 0.30, 2024: 0.20, 2025: 0.10})
    s = cleaner.div_per_share_stats(df, pd.Timestamp("2026-12-03"), years=3)
    assert s["median"] == 0.2
    assert s["min"] == 0.1
    assert s["latest"] == 0.1
    assert s["years_used"] == 3


def test_sustainable_yield_gate_pass_and_fallback():
    # 可持续口径达标 → 通过；可持续缺失 → 回退原单年口径
    m_ok = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                   dividend_yield=4.5, sustainable_yield=4.2, yield_basis="median_3y",
                   cont_div_years=12, payout_ratio=50)
    assert _value_gate_pass(m_ok, VG)
    m_fallback = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                         dividend_yield=4.5, sustainable_yield=None,
                         cont_div_years=12, payout_ratio=50)
    assert _value_pass_with(m_fallback)


def _value_pass_with(m):
    vg = dict(VG)
    return _value_gate_pass(m, vg)


def test_sustainable_yield_gate_rejects_low():
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                dividend_yield=5.0, sustainable_yield=3.5, yield_basis="min_3y",
                cont_div_years=12, payout_ratio=50)
    # 原单年口径达标（5.0≥4），但可持续口径 3.5<4 → 拒绝
    assert not _value_gate_pass(m, VG)


def test_suspicious_special_dividend_tag():
    params = {"vetoes": {"suspicious_special_dividend": {"payout_max": 100, "div_yoy_max": 100,
                                                         "tag": "疑似特别分红"}}}
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                payout_ratio=150.0, div_yoy=5.0)
    tags, _ = classifier.build_tags(m, params)
    assert "疑似特别分红" in tags
    # 分红率正常 → 不打标
    m2 = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                 payout_ratio=60.0, div_yoy=5.0)
    tags2, _ = classifier.build_tags(m2, params)
    assert "疑似特别分红" not in tags2
