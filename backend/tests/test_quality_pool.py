# -*- coding: utf-8 -*-
"""质量白马池硬门槛/打分回归（12-03 拍板，构造样本）。"""
from app.quality import quality_gate_pass, quality_score

QCFG = {"roe_min": 15.0, "revenue_cagr_min": 0.0, "np_cagr_min": 0.0,
        "cont_div_years_min": 5, "payout_min": 30.0, "payout_max": 70.0,
        "deduct_ratio_min": 0.7, "ocf_to_np_min": 0.8, "revenue_decline_max": -10.0,
        "roe_vol_low": 5.0, "bonus_soe": 5, "soe_name_keywords": ["中国", "华润"]}


def _g(**kw):
    base = {
        "roe_3y": [18.0, 20.0, 19.0], "roe_data_missing": False,
        "revenue_cagr_3y": 8.0, "np_cagr_3y": 10.0,
        "ded_cagr_3y": 9.0, "ded_ratio_median": 0.85, "ded_data_missing": False,
        "ocf_ratio_median": 1.0, "ocf_data_missing": False,
        "cont_div_years": 10, "div_data_missing": False, "payout_median": 45.0,
        "div_yield_avg": 3.0, "np_negative": False, "rev_deep_decline": False,
        "financial_data_missing": False, "pe": 18.0, "pb": 1.5,
    }
    base.update(kw)
    return base


def test_quality_pass():
    # ROE达标+成长正+分红正常+质量达标 → 入池
    ok, fails = quality_gate_pass(_g(), QCFG)
    assert ok, fails


def test_quality_roe_below_excluded():
    ok, fails = quality_gate_pass(_g(roe_3y=[18.0, 20.0, 14.0]), QCFG)
    assert not ok and "某年ROE<15%" in fails


def test_quality_revenue_decline_excluded():
    ok, fails = quality_gate_pass(_g(revenue_cagr_3y=-3.0, rev_deep_decline=True), QCFG)
    assert not ok and "营收负增长" in fails and "营收同比<-10%" in fails


def test_quality_payout_over_excluded():
    ok, fails = quality_gate_pass(_g(payout_median=75.0), QCFG)
    assert not ok and "分红率超30~70%" in fails


def test_quality_deduct_ratio_low_excluded():
    ok, fails = quality_gate_pass(_g(ded_ratio_median=0.6), QCFG)
    assert not ok and "扣非占比<0.7" in fails


def test_quality_ocf_low_excluded():
    ok, fails = quality_gate_pass(_g(ocf_ratio_median=0.7), QCFG)
    assert not ok and "净现比<0.8" in fails


def test_quality_div_missing_passes_with_flag():
    # 12-03 拍板：分红数据缺失 → 放行+标记（不误杀，缓存扩展后自动补筛）
    ok, fails = quality_gate_pass(_g(div_data_missing=True, cont_div_years=0,
                                     payout_median=None, div_yield_avg=None), QCFG)
    assert ok and "分红数据缺失(放行)" in fails


def test_quality_score_denominator_skips_missing():
    # 缺失≠0分：股息缺失时不计分母（各项满分合计 20+15+15+15+15+10=90）
    g = _g(div_yield_avg=None)
    sc = quality_score(g, QCFG)
    assert sc["denominator"] == 80  # 90 - 股息10
    sc2 = quality_score(_g(), QCFG)
    assert sc2["denominator"] == 90


def test_quality_soe_bonus():
    sc = quality_score(_g(name="中国中铁"), QCFG)
    sc_plain = quality_score(_g(name="某某公司"), QCFG)
    assert sc["bonus"] == 5 and sc_plain["bonus"] == 0
    assert sc["score"] == sc_plain["score"] + 5
