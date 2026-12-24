# -*- coding: utf-8 -*-
"""数据卫生回归测试：脏值清洗、行序缺陷、陈旧数据门禁、银行豁免。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
案例来源：2026-12-03 复盘——000726 脏值、baostock 现金流倒序缓存、
sanitize 统计元组恒真 bug。每个案例对应一次真实事故。
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import cleaner, validator  # noqa: E402
from app.params import bonus_max, compute_bonus  # noqa: E402
from app.sanitize import sanitize_df  # noqa: E402
from app.scoring import Metrics, total_score  # noqa: E402

NOW = pd.Timestamp("2026-12-03")


# ---------- sanitize_df：四条铁律 ----------

def test_sanitize_pct_string():
    df = pd.DataFrame({"净资产收益率": ["24.81%", "3.75%"]})
    out, stats = sanitize_df(df)
    assert out["净资产收益率"].tolist() == [24.81, 3.75]
    assert stats["净资产收益率"] == 2


def test_sanitize_bool_placeholder():
    # false 被 to_numeric 静默转 0 比 NaN 更毒——必须归 null
    df = pd.DataFrame({"净利润": [1.0, False, None]})
    out, _ = sanitize_df(df)
    assert out["净利润"].isna().tolist() == [False, True, True]


def test_sanitize_cn_unit():
    df = pd.DataFrame({"净利润": ["609.28万", "1.06亿"]})
    out, _ = sanitize_df(df)
    assert out["净利润"].tolist() == [6092800.0, 106000000.0]


def test_sanitize_date_column_untouched():
    df = pd.DataFrame({"报告期": ["1994-12-31", "2026-09-30"], "资产负债率": ["61.85%"] * 2})
    out, _ = sanitize_df(df)
    assert out["报告期"].tolist() == ["1994-12-31", "2026-09-30"]
    assert out["资产负债率"].tolist() == [61.85, 61.85]


def test_sanitize_idempotent():
    df = pd.DataFrame({"净资产收益率": ["24.81%", False, "1.06亿"], "报告期": ["2020-01-01"] * 3})
    once, _ = sanitize_df(df)
    twice, stats2 = sanitize_df(once)
    assert stats2 == {}          # 第二遍零清洗
    pd.testing.assert_frame_equal(once, twice)


# ---------- cashflow_metrics：行序缺陷（2026-12-03 复盘实锤） ----------

def _cashflow_rows():
    """模拟 baostock 倒序缓存：最新在前、最老（2003）在后。"""
    return [
        {"REPORT_DATE": "2026-09-30", "NETCASH_OPERATE": 300.0, "NETPROFIT": 200.0,
         "CONSTRUCT_LONG_ASSET": 50.0, "DIV_PAY": 100.0},
        {"REPORT_DATE": "2025-12-31", "NETCASH_OPERATE": 280.0, "NETPROFIT": 190.0,
         "CONSTRUCT_LONG_ASSET": 40.0, "DIV_PAY": 90.0},
        {"REPORT_DATE": "2003-12-31", "NETCASH_OPERATE": 10.0, "NETPROFIT": 5.0,
         "CONSTRUCT_LONG_ASSET": 1.0, "DIV_PAY": 2.0},
    ]


def test_cashflow_reversed_order_uses_latest():
    """倒序缓存：iloc[-1] 会取 2003 年的行——必须按报告期排序后取最新。"""
    df = pd.DataFrame.from_records(list(reversed(_cashflow_rows())))
    ocf, fcf, payout = cleaner.cashflow_metrics(df)
    # 净现比取最新报告期（300/200=1.5）；FCF覆盖与分红率只用年报 2025-12-31
    # （12-24 起：季度累计行的分红支出是全年已派现金，与当季净利润混比失真）
    assert (ocf, fcf, payout) == (1.5, 2.67, 47.37)


def test_cashflow_latest_row_missing_falls_back():
    """最新报告期字段缺失时向前找首个可算的行，不降级到陈旧行也不返回全空。"""
    rows = _cashflow_rows()
    rows[0] = {"REPORT_DATE": "2026-09-30"}   # 最新期无数据
    df = pd.DataFrame.from_records(rows)
    ocf, _, _ = cleaner.cashflow_metrics(df)
    assert ocf == pytest.approx(280.0 / 190.0, abs=0.01)


# ---------- validator：脏值与陈旧数据门禁 ----------

def test_validator_rejects_dirty_values():
    df = pd.DataFrame({"报告期": ["2026-09-30"], "净资产收益率": ["24.81%"],
                       "净利润": [False]})
    ok, issues = validator.validate_df("financial", df)
    assert not ok and any("脏值" in i for i in issues)


def test_validator_rejects_stale_report():
    df = pd.DataFrame({"REPORT_DATE": ["2003-12-31"], "NETCASH_OPERATE": [1.0]})
    ok, issues = validator.validate_df("cashflow", df)
    assert not ok and any("3 年" in i for i in issues)


def test_validator_accepts_clean_fresh():
    df = pd.DataFrame({"报告期": ["2026-09-30"], "净资产收益率": [24.81],
                       "净利润": [1.0]})
    ok, issues = validator.validate_df("financial", df)
    assert ok, issues


# ---------- 银行豁免：缺失项不计分不占上限 ----------

def _params():
    return {
        "deductions": [],
        "bonus": [
            {"key": "ocf_to_np", "label": "净现比", "field": "ocf_to_np",
             "type": "tiers", "direction": "higher", "exempt_if": "is_bank",
             "tiers": [[1.2, 13], [0, 3]]},
            {"key": "pb", "label": "PB", "field": "pb",
             "type": "tiers", "direction": "lower", "tiers": [[1.0, 4], [100000, 1]]},
        ],
    }


def test_bank_exempt_missing_field():
    """银行 ocf_to_np 缺失（银保监口径无此字段）→ 不计分不占上限。"""
    m = Metrics(symbol="601398", name="工商银行", industry="银行", close=5.0,
                is_bank=True, ocf_to_np=None, pb=0.6)
    detail = compute_bonus(m, _params())
    assert "净现比" not in detail            # 豁免：不进明细
    assert detail["PB"] == 4
    assert bonus_max(_params(), m) == 4      # 上限同步剔除


def test_non_bank_missing_exempt_from_max():
    """非银保缺失 → 一律剔除分母（缺失≠0分，阶段6拍板），行级标 na_field_missing。"""
    m = Metrics(symbol="000726", name="测试", industry="造纸", close=5.0,
                is_bank=False, ocf_to_np=None, pb=0.6)
    detail = compute_bonus(m, _params())
    assert "净现比" not in detail            # 剔除：不进明细
    assert detail["PB"] == 4
    assert bonus_max(_params(), m) == 4      # 上限同步剔除
    assert total_score(m, _params())["bonus_max"] == 4


def test_div_pay_fallback_assign_dividend():
    """DIV_PAY 可得 → 优先用；缺失 → 回退 ASSIGN_DIVIDEND_PORFIT；双缺 → None
    （阶段6拍板 b：东财主源该科目字段名不同，含利息、覆盖倍数偏保守）。"""
    import pandas as pd
    from app import cleaner
    base = {"REPORT_DATE": "2025-12-31", "NETCASH_OPERATE": 1000,
            "NETPROFIT": 500, "CONSTRUCT_LONG_ASSET": 100}
    ocf, fcf, payout = cleaner.cashflow_metrics(pd.DataFrame([dict(base, DIV_PAY=200)]))
    assert fcf == round((1000 - 100) / 200, 2)          # DIV_PAY 优先
    ocf2, fcf2, _ = cleaner.cashflow_metrics(
        pd.DataFrame([dict(base, DIV_PAY=None, ASSIGN_DIVIDEND_PORFIT=400)]))
    assert fcf2 == round((1000 - 100) / 400, 2)         # 回退 ASSIGN_DIVIDEND_PORFIT
    ocf3, fcf3, _ = cleaner.cashflow_metrics(
        pd.DataFrame([dict(base, DIV_PAY=None, ASSIGN_DIVIDEND_PORFIT=None)]))
    assert fcf3 is None                                  # 双缺 → None（剔除分母）
