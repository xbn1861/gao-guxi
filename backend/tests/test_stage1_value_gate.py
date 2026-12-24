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
from app.snapshot import _is_insurance, _merged_cont_years, _value_gate_pass  # noqa: E402
from app.params import load_params  # noqa: E402

PARAMS_SNAPSHOT = load_params(refresh=True)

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


def test_merged_cont_years_takes_min_when_both_sources():
    # 双源可用取 min（保守）：本地 20、网页 13 → 13，非单源
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0, cont_div_years=20)
    cont, single = _merged_cont_years(m, {"000000": 13}, merge="min")
    assert cont == 13 and single is False
    # max 模式口径可配置
    cont_max, _ = _merged_cont_years(m, {"000000": 13}, merge="max")
    assert cont_max == 20


def test_merged_cont_years_single_source_marked():
    # 仅网页源 → 用网页并标 single_source
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0, cont_div_years=None)
    cont, single = _merged_cont_years(m, {"000000": 15}, merge="min")
    assert cont == 15 and single is True
    # 仅本地源 → 用本地并标 single_source
    m2 = Metrics(symbol="000000", name="测试", industry="", close=10.0, cont_div_years=12)
    cont2, single2 = _merged_cont_years(m2, {}, merge="min")
    assert cont2 == 12 and single2 is True


def test_single_source_still_gated_by_min_threshold():
    # 单源数据也必须过硬门槛（不得静默当双源）
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                dividend_yield=4.5, sustainable_yield=4.2, yield_basis="median_3y",
                cont_div_years=None, payout_ratio=50)
    cont, single = _merged_cont_years(m, {"000000": 11}, merge="min")
    m.cont_div_years = cont
    assert single is True
    assert _value_gate_pass(m, VG)


VG_COV = dict(VG, coverage_min=1.0)


def _base_metrics(**kw):
    return Metrics(symbol="000000", name="测试", industry="", close=10.0,
                   dividend_yield=4.5, sustainable_yield=4.2, yield_basis="median_3y",
                   cont_div_years=12, **kw)


def test_coverage_gate_pass():
    # OCF 覆盖 ≥1.0 → 通过（12-24 起 FCF 覆盖已摘除，单一口径）
    m = _base_metrics(coverage_ocf=1.2)
    assert _value_gate_pass(m, VG_COV)


def test_coverage_gate_rejects():
    # OCF 覆盖 <1.0 → 拒绝（不再有 FCF 或关系兜底）
    m = _base_metrics(coverage_ocf=0.5)
    assert not _value_gate_pass(m, VG_COV)


def test_coverage_gate_insufficient_data_passes():
    # 覆盖数据缺失 → 放行交打分层（缺失≠0分）
    m = _base_metrics(coverage_ocf=None)
    assert _value_gate_pass(m, VG_COV)


def test_coverage_gate_fi_exempt():
    # 银行、保险均豁免覆盖约束：覆盖不达标仍通过（阶段4专用门禁接管）
    assert _value_gate_pass(_base_metrics(coverage_ocf=0.5, is_bank=True), VG_COV)
    assert _value_gate_pass(_base_metrics(coverage_ocf=0.5, is_insurance=True), VG_COV)


def test_insurance_detected_by_symbol_list():
    # 中国平安名称/行业都不含"保险"：靠 value_gate.insurance_symbols 名单显式豁免
    assert _is_insurance("601318", "", "中国平安", PARAMS_SNAPSHOT) is True
    assert _is_insurance("601336", "", "新华保险", PARAMS_SNAPSHOT) is True
    assert _is_insurance("600741", "汽车零部件", "华域汽车", PARAMS_SNAPSHOT) is False
