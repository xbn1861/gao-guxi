# -*- coding: utf-8 -*-
"""参数驱动规则引擎与防价值陷阱因子单元测试。

运行：pytest backend/tests/test_scoring.py -v
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.classifier import (POOL_NEARLY, POOL_NONE, POOL_QUALITY, POOL_ZANGU,
                            build_tags, check_gates, classify, position_advice)
from app.params import bonus_max, compute_deductions, load_params
from app.scoring import Metrics, total_score

PARAMS = load_params(refresh=True)


def _params() -> dict:
    return copy.deepcopy(PARAMS)


def _m(**kw) -> Metrics:
    base = dict(symbol="601398", name="工商银行", industry="银行",
                close=5.0, pb=0.6, pe=5.5, turnover=0.2,
                dividend_yield=6.5, div_yoy=8, payout_ratio=30,
                roe_3y=11.5, debt_ratio=92, fcf_cover=None, ocf_to_np=None,
                price_position=35, np_yoy=2, is_bank=True)
    base.update(kw)
    return Metrics(**base)


# ---------- 参数化校验 ----------

def test_bonus_max_is_103():
    """加分项上限：12-02 剔伪重构后 PE/换手已删，当前配置合计 103。"""
    assert bonus_max(PARAMS) == 103, "加分项上限合计必须为103"


def test_gate_change_via_config():
    """改配置不改代码：PB 门槛从 1.0 收紧到 0.8。"""
    m = _m(pb=0.9)
    assert check_gates(m, PARAMS)["PB≤1"] is True
    tight = copy.deepcopy(PARAMS)
    tight["gates"][0]["value"] = 0.8
    assert check_gates(m, tight)["PB≤1"] is False
    assert check_gates(_m(pb=0.7), tight)["PB≤1"] is True


# ---------- 基础打分 ----------

def test_full_pass_stock():
    """四大门槛全中 + PB历史低位加分。"""
    m = _m(is_csoe=True, pb_percentile=0.08, coverage_ocf=1.2)
    score = total_score(m, PARAMS)
    gates = check_gates(m, PARAMS)
    pool, _ = classify(m, gates, PARAMS)
    assert all(gates.values())
    assert pool == POOL_ZANGU
    # 股息12+分红增长6+覆盖稳定性6+ROE6+PB6+央企2+行业3+买点2+盈利成长5 = 48
    # + PB历史低位5 = 53（阶段4收尾裁决：覆盖稳定性同口径计分，恢复阶段3口径；
    # 净现比/FCF/连续分红为银行豁免或缺失不计分，不占 bonus_max 的修正列阶段6）
    assert score["total"] == 53
    assert score["detail"]["PB历史低位"] == 5
    assert score["detail"]["分红覆盖稳定性"] == 6


def test_div_no_growth_zero_and_deduct():
    """分红不增长得0分，且触发零增长(-6)；-10% 未超30% 不触发减息。"""
    m = _m(div_yoy=-10)
    score = total_score(m, PARAMS)
    names = [n for n, _ in score["deductions"]]
    assert score["detail"]["分红增长"] == 0
    assert "零增长" in names
    assert "减息" not in names


def test_blacklist_veto():
    """夕阳行业一票否决。"""
    m = _m(industry="房地产开发")
    gates = check_gates(m, PARAMS)
    pool, detail = classify(m, gates, PARAMS)
    assert pool == POOL_NONE and "一票否决" in detail


def test_nearly_pool():
    """只差一项门槛 → 差一点·等达标。"""
    m = _m(dividend_yield=4.5)
    gates = check_gates(m, PARAMS)
    pool, detail = classify(m, gates, PARAMS)
    assert pool == POOL_NEARLY and "股息" in detail


def test_quality_pool():
    """PB>1 但质地优 → 优质公司·等好价。"""
    m = _m(pb=1.5, pe=20, dividend_yield=3, debt_ratio=30, np_yoy=8)
    gates = check_gates(m, PARAMS)
    pool, _ = classify(m, gates, PARAMS)
    assert pool == POOL_QUALITY


# ---------- 防价值陷阱因子 ----------

def test_fake_high_yield_excluded():
    """假高息：股息率>15% 且 PE 极高/缺失 → 异常高息标签+警报，禁止入攒股池。"""
    m = _m(dividend_yield=18.2, pe=None)
    tags, alerts = build_tags(m, PARAMS)
    assert "异常高息" in tags
    assert alerts, "异常高息必须触发警报"
    gates = check_gates(m, PARAMS)
    pool, reason = classify(m, gates, PARAMS)
    assert pool == POOL_NONE and "异常高息" in reason
    # PE 极高但股息率也异常高 → 同样拦截
    m2 = _m(dividend_yield=20, pe=200)
    tags2, _ = build_tags(m2, PARAMS)
    assert "异常高息" in tags2


def test_normal_high_yield_not_flagged():
    """股息率>15% 但 PB 极低（股价暴跌致）也算异常——PE 正常时不触发。"""
    m = _m(dividend_yield=16, pe=6)
    tags, alerts = build_tags(m, PARAMS)
    assert "异常高息" not in tags and not alerts


def test_cashflow_quality_tag():
    """现金流质量：净现比 < 80% → 现金流恶化标签，防止借钱分红。"""
    m = _m(ocf_to_np=0.55)
    tags, _ = build_tags(m, PARAMS)
    assert "现金流恶化" in tags
    tags2, _ = build_tags(_m(ocf_to_np=0.9), PARAMS)
    assert "现金流恶化" not in tags2


def test_div_gap_deduction():
    """分红连续性：5年内断档 → 扣10分。"""
    m = _m(div_gap_count=1)
    deductions = compute_deductions(m, PARAMS)
    assert ("历史分红断档", -10) in deductions


def test_div_gap_kickout_config():
    """断档直接踢出攒股池（配置开关）。"""
    m = _m(div_gap_count=1)
    gates = check_gates(m, PARAMS)
    p = _params()
    p["vetoes"]["div_gap"]["exclude_from_pool"] = True
    pool, reason = classify(m, gates, p)
    assert pool == POOL_NONE and "踢出" in reason
    # 默认不踢出，只扣分
    pool2, _ = classify(m, gates, PARAMS)
    assert pool2 == POOL_ZANGU


def test_pb_percentile_bonus_threshold():
    """PB历史低位：仅处于最低10%时加分。"""
    assert total_score(_m(pb_percentile=0.05), PARAMS)["detail"]["PB历史低位"] == 5
    assert total_score(_m(pb_percentile=0.5), PARAMS)["detail"].get("PB历史低位") is None


def test_no_recent_dividend_excluded():
    """近一年无分红 → 股息率归零并剔除，而不是报错。"""
    m = _m(dividend_yield=0.0, no_recent_dividend=True)
    gates = check_gates(m, PARAMS)
    assert gates["股息≥5%"] is False
    pool, reason = classify(m, gates, PARAMS)
    assert pool == POOL_NONE and "无分红" in reason


# ---------- 打标 ----------

def test_tags():
    tags, alerts = build_tags(_m(is_csoe=True, is_regional_bank=True,
                                 div_yoy=-40, np_yoy=-5), PARAMS)
    assert tags == ["国", "区", "红减", "红降"]
    assert alerts == []
    # 银行豁免橙杠
    tags2, _ = build_tags(_m(debt_ratio=92, is_bank=True), PARAMS)
    assert "橙杠" not in tags2
    tags3, _ = build_tags(_m(debt_ratio=80, is_bank=False, industry="煤炭开采加工"), PARAMS)
    assert "橙杠" in tags3


def test_position_advice():
    assert position_advice(POOL_ZANGU, 30, PARAMS) == "从容分批"
    assert position_advice(POOL_ZANGU, 95, PARAMS) == "等回调"
    assert position_advice(POOL_QUALITY, 30, PARAMS).startswith("低位")
    assert position_advice(POOL_NONE, 50, PARAMS) == "--"


# ---------- 数据缺失时的行为（防筛选失真） ----------

def test_cashflow_missing_conservative():
    """现金流数据缺失：银行豁免（不计分不占上限，缺失≠0分），且不打现金流恶化标。"""
    m = _m(ocf_to_np=None)
    score = total_score(m, PARAMS)
    assert score["detail"].get("净现比") is None   # 银行豁免：该项不出现在明细
    assert score["bonus_max"] == bonus_max(PARAMS, m)
    tags, _ = build_tags(m, PARAMS)
    assert "现金流恶化" not in tags


def test_cashflow_bad_deduct_config():
    """现金流质量扣分开关：配置 deduct 后不达标即扣分。"""
    p = _params()
    p["cashflow_quality"]["deduct"] = -5
    m = _m(ocf_to_np=0.55)
    score = total_score(m, p)
    assert score["detail"]["现金流恶化"] == -5


def test_cashflow_metrics_nan_cleaner():
    """cleaner.cashflow_metrics 对空表/NaN 全量降级为 (None, None, None)。"""
    from app.cleaner import cashflow_metrics
    import pandas as pd
    assert cashflow_metrics(pd.DataFrame()) == (None, None, None)
    assert cashflow_metrics(None) == (None, None, None)
    bad = pd.DataFrame({"NETCASH_OPERATE": [None], "NETPROFIT": [None],
                        "CONSTRUCT_LONG_ASSET": [None], "DIV_PAY": [None]})
    assert cashflow_metrics(bad) == (None, None, None)


def test_cashflow_metrics_normal():
    """正常现金流数据：净现比、FCF 覆盖与分红率计算正确。"""
    from app.cleaner import cashflow_metrics
    import pandas as pd
    df = pd.DataFrame({"REPORT_DATE": ["2025-12-31"],
                       "NETCASH_OPERATE": [1000.0], "NETPROFIT": [800.0],
                       "CONSTRUCT_LONG_ASSET": [200.0], "DIV_PAY": [500.0]})
    assert cashflow_metrics(df) == (1.25, 1.6, 62.5)
