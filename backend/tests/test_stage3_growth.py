# -*- coding: utf-8 -*-
"""阶段3评分多年化回归测试：CAGR 计算/扣非口径/缺失降级（构造样本+真实缓存）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import json
from pathlib import Path

import pandas as pd

from app.cleaner import cash_quality_3y, div_growth_stats, np_growth_stats

CACHE = Path(__file__).resolve().parent.parent / "cache"
NOW = pd.Timestamp("2026-12-03")


def _fin_df(rows):
    return pd.DataFrame(rows)


def test_np_growth_deduct_full():
    # 扣非 4 年齐全（2021-2024）→ 扣非 CAGR，basis=deduct_non_recurring
    rows = [{"报告期": f"{y}-12-31", "净利润": 100.0, "扣非净利润": 90.0}
            for y in range(2021, 2025)]
    out = np_growth_stats(_fin_df(rows), years=3)
    assert out["basis"] == "deduct_non_recurring"
    assert out["cagr"] == 0.0 and out["note"] is None


def test_np_growth_deduct_missing_fallback():
    # 任一年扣非缺失 → 整段回退净利润（禁止混口径），注明含非经常性损益
    rows = [
        {"报告期": "2021-12-31", "净利润": 100.0, "扣非净利润": 90.0},
        {"报告期": "2022-12-31", "净利润": 110.0, "扣非净利润": None},
        {"报告期": "2023-12-31", "净利润": 120.0, "扣非净利润": 100.0},
        {"报告期": "2024-12-31", "净利润": 133.1, "扣非净利润": 110.0},
    ]
    out = np_growth_stats(_fin_df(rows), years=3)
    assert out["basis"] == "net_profit_fallback"
    assert out["cagr"] == round(((133.1 / 100.0) ** (1 / 3) - 1) * 100, 2)
    assert out["note"] == "未用扣非，受非经常性损益影响"


def test_np_growth_insufficient_years():
    # 不足 years+1 个年度值 → single_year_fallback（缺失降级，不当 0 分）
    rows = [{"报告期": "2023-12-31", "净利润": 100.0, "扣非净利润": 90.0},
            {"报告期": "2024-12-31", "净利润": 110.0, "扣非净利润": 95.0}]
    out = np_growth_stats(_fin_df(rows), years=3)
    assert out["basis"] == "single_year_fallback" and out["cagr"] is None


def test_np_growth_no_mixed_basis():
    # 混口径禁止：3 年里只有 2 年扣非也不得用扣非 CAGR
    rows = [
        {"报告期": "2021-12-31", "净利润": 100.0, "扣非净利润": 200.0},
        {"报告期": "2022-12-31", "净利润": 110.0, "扣非净利润": 200.0},
        {"报告期": "2023-12-31", "净利润": 120.0, "扣非净利润": None},
        {"报告期": "2024-12-31", "净利润": 130.0, "扣非净利润": 200.0},
    ]
    out = np_growth_stats(_fin_df(rows), years=3)
    assert out["basis"] == "net_profit_fallback"


def test_div_growth_stats():
    # 真实缓存（000783 全历史分红）→ div_cagr_3y 或降级；空 df → single_year_fallback
    p = CACHE / "dividend" / "000783.json"
    if p.exists():
        df = pd.DataFrame(json.loads(p.read_text(encoding="utf-8")))
        out = div_growth_stats(df, NOW, years=3)
        assert out["basis"] in ("div_cagr_3y", "single_year_fallback")
    empty = div_growth_stats(pd.DataFrame(), NOW, years=3)
    assert empty["basis"] == "single_year_fallback" and empty["cagr"] is None


def test_np_growth_empty_cache_no_error():
    # 缓存中不存在的股票（未来新入表）→ 降级不报错、不当 0 分
    out = np_growth_stats(pd.DataFrame(), years=3)
    assert out["basis"] == "single_year_fallback" and out["cagr"] is None
    assert out["cagr"] is not 0  # noqa: F632 — 缺失不是 0 分


def test_cash_quality_3y_median():
    # 逐年 OCF/净利润 比值的中位数
    rows = [{"REPORT_DATE": f"{y}-12-31 00:00:00", "NETCASH_OPERATE": o, "NETPROFIT": n}
            for y, o, n in [("2022", 100, 100), ("2023", 200, 100), ("2024", 300, 100)]]
    out = cash_quality_3y(_fin_df(rows), years=3)
    assert out == 2.0
    assert cash_quality_3y(pd.DataFrame(), years=3) is None
