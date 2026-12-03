# -*- coding: utf-8 -*-
"""baostock 备用源：代码转换/口径对齐/现金流比率回退，纯离线测试。

运行：pytest backend/tests/test_baostock_source.py -v
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.baostock_source import _merge_financial, to_bs_code
from app.cleaner import _normalize_div, cashflow_metrics


# ---------- 代码转换 ----------

def test_to_bs_code_all_exchanges():
    assert to_bs_code("601398") == "sh.601398"   # 沪主板
    assert to_bs_code("688001") == "sh.688001"   # 科创板
    assert to_bs_code("000001") == "sz.000001"   # 深主板
    assert to_bs_code("300514") == "sz.300514"   # 创业板
    assert to_bs_code("430047") == "bj.430047"   # 北交所
    assert to_bs_code("830799") == "bj.830799"   # 北交所


# ---------- 财务合并：列名对齐东财口径（FIN_COLS 别名） ----------

def test_merge_financial_columns_match_cleaner():
    df = _merge_financial(roe_map={2022: "11.5", 2023: "12.1"},
                          debt_map={2023: "92.3"},
                          growth_map={2023: "5.2"})
    assert list(df.columns) == ["报告期", "加权净资产收益率", "资产负债率", "净利润增长率",
                                "每股收益"]
    assert df.iloc[-1]["报告期"] == "2023-12-31"          # 按报告期升序
    assert df.iloc[-1]["资产负债率"] == "92.3"
    assert pd.isna(df.iloc[0]["资产负债率"])              # 缺失年份为空，不报错


# ---------- 现金流：baostock CFOToNP 比率口径回退 ----------

def test_cashflow_cfotonp_fallback():
    """只有 baostock 比率口径时净现比可用，FCF 覆盖保守降级为 None。"""
    df = pd.DataFrame({"报告期": ["2022-12-31", "2023-12-31"],
                       "CFOToNP": ["0.95", "1.10"]})
    ocf_to_np, fcf_cover, payout = cashflow_metrics(df)
    assert ocf_to_np == 1.10                              # 取最近报告期
    assert fcf_cover is None and payout is None


def test_cashflow_raw_amounts_still_win():
    """东财原始金额口径优先，不被 CFOToNP 覆盖。"""
    df = pd.DataFrame({"NETCASH_OPERATE": [1000], "NETPROFIT": [800],
                       "CONSTRUCT_LONG_ASSET": [200], "DIV_PAY": [500],
                       "CFOToNP": ["0.01"]})
    ocf_to_np, fcf_cover, payout = cashflow_metrics(df)
    assert ocf_to_np == 1.25
    assert fcf_cover == 1.6
    assert payout == 62.5


def test_cashflow_missing_conservative():
    """全缺 → (None, None, None)：净现比加分记 0、不打现金流恶化标。"""
    ocf_to_np, fcf_cover, payout = cashflow_metrics(pd.DataFrame())
    assert ocf_to_np is None and fcf_cover is None and payout is None


# ---------- 分红：baostock 列名对齐 DIV_COLS 别名 ----------

def test_dividend_baostock_columns_normalized():
    df = pd.DataFrame({
        "dividOperateDate": ["2023-07-05", "2023-11-20", ""],   # 空日期=预案，剔除
        "dividCashPsBeforeTax": ["0.305", "0.208", "0.1"],
    })
    norm = _normalize_div(df.rename(
        columns={"dividOperateDate": "除权除息日",
                 "dividCashPsBeforeTax": "每股股利(税前)"}))
    assert norm is not None and len(norm) == 2               # 预案被剔除
    assert set(norm["fy"]) == {2023}
    assert norm["per_share"].sum() == 0.305 + 0.208
