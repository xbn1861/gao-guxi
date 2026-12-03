# -*- coding: utf-8 -*-
"""成长池硬门槛/打分回归（12-03 拍板，构造样本）。"""
from app.growth import growth_gate_pass, growth_score, growth_metrics

GCFG = {"div_yield_min": 3.0, "np_cagr_min": 10.0, "np_yoy_positive": True,
        "latest_q_yoy_positive": True, "revenue_cagr_min": 0.0,
        "deduct_ratio_min": 0.7, "min_np": 1.0, "peg_max": 1.5,
        "score": {"div_stability": {"ratio_high": 0.8, "ratio_mid": 0.6},
                  "quality_high_ratio": 0.9, "peg_full": 1.0,
                  "bonus_cont_div": 3, "bonus_deduct_cagr": 2}}


def _g(**kw):
    base = {
        "np_cagr_3y": 12.0, "rev_cagr_3y": 8.0, "np_yoy_3y": [5.0, 8.0, 10.0],
        "latest_q_yoy": 3.0, "div_yields_3y": [3.5, 3.2, 3.6],
        "div_data_missing": False, "ded_ratio": 0.85, "ded_cagr": 13.0,
        "ded_data_missing": False, "peg": 1.0, "min_np": 5.0, "cont_div_years": 6,
    }
    base.update(kw)
    return base


def test_growth_pool_pass():
    # 股息3%+成长10%+营收正+扣非达标+PEG≤1.5 → 通过
    ok, fails = growth_gate_pass(_g(), GCFG)
    assert ok and not fails


def test_np_negative_yoy_excluded():
    # 某年净利负增长 → 出局
    ok, fails = growth_gate_pass(_g(np_yoy_3y=[5.0, -2.0, 10.0]), GCFG)
    assert not ok and "某年净利负增长" in fails


def test_latest_q_negative_excluded():
    ok, fails = growth_gate_pass(_g(latest_q_yoy=-1.0), GCFG)
    assert not ok and "最新季净利负增长" in fails


def test_revenue_decline_excluded():
    # 营收负增长（减收增利）→ 出局
    ok, fails = growth_gate_pass(_g(rev_cagr_3y=-3.0), GCFG)
    assert not ok and "营收负增长" in fails


def test_peg_too_high_excluded():
    # PEG>1.5 → 出局
    ok, fails = growth_gate_pass(_g(peg=1.67), GCFG)
    assert not ok and "PEG>1.5" in fails


def test_deduct_ratio_low_excluded():
    # 扣非/净利润<0.7 → 出局（增长靠非经常性损益）
    ok, fails = growth_gate_pass(_g(ded_ratio=0.5), GCFG)
    assert not ok and "扣非占比<0.7" in fails


def test_low_base_excluded():
    # 低基数：最新年度净利润<1亿 → 出局
    ok, fails = growth_gate_pass(_g(min_np=0.5), GCFG)
    assert not ok and "净利润<1亿(低基数)" in fails


def test_div_yield_one_year_below_excluded():
    # 方案1b（12-03 拍板）：至少2年≥3%才通过；仅1年达标 → 出局（防一次性高分红）
    ok, fails = growth_gate_pass(_g(div_yields_3y=[3.5, 2.8, 2.6]), GCFG)
    assert not ok and "股息率≥3.0%不足2年" in fails


def test_div_yield_at_least_two_years_passes():
    # 方案1b：近3年至少2年≥3%（最新一年2.67%可放行）→ 通过
    ok, fails = growth_gate_pass(_g(div_yields_3y=[4.24, 4.09, 2.67]), GCFG)
    assert ok, fails


def test_div_data_missing_excluded():
    # 高股息是定义性门槛：股息数据缺失=无法验证 → 出局（与收息池"缺失=无分红"同口径）
    ok, fails = growth_gate_pass(_g(div_yields_3y=[], div_data_missing=True), GCFG)
    assert not ok and "股息数据缺失" in fails


def test_div_yield_unit_decimal_cache_to_percent():
    # 单位回归（12-03 bug）：dividend 缓存「现金分红-股息率」是小数（0.04=4%），
    # growth_metrics 必须转百分数，否则 0.04 < 3.0 门槛把高股息股全误杀
    import pandas as pd
    spot = {"symbol": "600926", "name": "杭州银行", "pe": 5.0, "pb": 0.8,
            "amount": 10000, "turnover": 1.0, "industry": "银行"}
    fin = pd.DataFrame([
        {"报告期": "2022-12-31", "净利润": 1.0e9, "净利润同比增长率": 20.0,
         "扣非净利润": 0.95e9, "营业总收入": 3.0e9, "每股经营现金流": None, "基本每股收益": None},
        {"报告期": "2023-12-31", "净利润": 1.2e9, "净利润同比增长率": 20.0,
         "扣非净利润": 1.15e9, "营业总收入": 3.3e9, "每股经营现金流": None, "基本每股收益": None},
        {"报告期": "2024-12-31", "净利润": 1.45e9, "净利润同比增长率": 20.8,
         "扣非净利润": 1.4e9, "营业总收入": 3.5e9, "每股经营现金流": None, "基本每股收益": None},
        {"报告期": "2025-12-31", "净利润": 1.7e9, "净利润同比增长率": 17.2,
         "扣非净利润": 1.65e9, "营业总收入": 3.7e9, "每股经营现金流": None, "基本每股收益": None},
    ])
    div = pd.DataFrame([
        {"报告期": "2023-12-31T00:00:00.000", "现金分红-股息率": 0.04},
        {"报告期": "2024-12-31T00:00:00.000", "现金分红-股息率": 0.045},
        {"报告期": "2025-12-31T00:00:00.000", "现金分红-股息率": 0.04},
    ])
    g = growth_metrics(spot, fin, div, GCFG)
    assert g["div_yields_3y"] == [4.0, 4.5, 4.0]  # 百分数口径
    ok, fails = growth_gate_pass(g, GCFG)
    assert ok, fails  # 股息 4%≥3% 不再被 0.04<3.0 误杀


def test_growth_score_denominator_skips_missing():
    # 缺失≠0分：股息数据缺失 → 两项剔除分母（100-30=70）
    g = _g(div_yields_3y=[], div_data_missing=True)
    s = growth_score(g, GCFG)
    assert s["denominator"] == 70.0
    assert "股息水平" not in s["detail"]


def test_growth_score_full():
    g = _g(np_cagr_3y=35.0, rev_cagr_3y=12.0, ded_cagr=40.0, cont_div_years=6)
    s = growth_score(g, GCFG)
    # 股息持续性15+股息水平8+净利成长25+成长稳定性+营收一致性10+盈利质量10+估值10
    assert s["detail"]["净利成长"] == 25
    assert s["detail"]["估值合理性"] == 10
    assert s["bonus"] == 3 + 2  # 连续分红≥5年 + 扣非CAGR>净利CAGR
    assert s["denominator"] == 100.0
