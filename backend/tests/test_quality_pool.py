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


def test_quality_div_missing_goes_to_pending(monkeypatch):
    # 12-03 拍板：分红数据缺失 → gate 放行但不进正式池，路由到待补分红观察名单
    g = _g(div_data_missing=True, cont_div_years=0, payout_median=None, div_yield_avg=None)
    ok, fails = quality_gate_pass(g, QCFG)
    assert ok and "分红数据缺失(放行)" in fails
    import pandas as pd
    from app.quality import build_quality_pool
    fin = pd.DataFrame([
        {"报告期": f"{y}-12-31", "净利润": 1.0e9 + i * 1e8, "净利润同比增长率": 10.0,
         "扣非净利润": 0.9e9 + i * 1e8, "营业总收入": 3.0e9 + i * 3e8, "净资产收益率": 18.0,
         "基本每股收益": 1.0, "每股经营现金流": 1.2, "营业总收入同比增长率": 8.0}
        for i, y in enumerate(("2023", "2024", "2025"))])
    monkeypatch.setattr("app.quality._load_cache",
                        lambda kind, symbol: fin if kind == "financial" else None)
    spot = pd.DataFrame([
        {"symbol": "600000", "name": "测试白马", "pe": 15.0, "pb": 1.5,
         "amount": 10000000, "turnover": 1.0, "industry": "银行", "close": 10.0}])
    params = {"quality": {**QCFG, "enabled": True}, "vetoes": {"industry_blacklist": []}}
    res = build_quality_pool(spot, params)
    assert not res["passed"] and len(res["pending_div"]) == 1  # 不进正式池
    assert res["pending_div"][0]["fails"] == ["分红数据缺失(放行)"]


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
