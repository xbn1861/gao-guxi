# -*- coding: utf-8 -*-
"""结论分数计算引擎（参数驱动版）。

规则引擎本身不含任何硬编码阈值：档位、权重、扣分、门槛全部来自
strategy_params.json（见 params.py）。加分项基础满分 105（可由配置校验），
另加「PB历史低位」等额外因子。

新增防价值陷阱因子（通过 params.deductions 数据驱动，不在代码里写死）：
- 分红断档：历史断档口径（div_gap_count 历史分红断档年数，与硬门槛 cont≥10
  为不同维度，不冲突），≥1 → 扣分（默认 -10），可配置直接踢出攒股池；
- PB历史低位：当前 PB 处于近 5 年最低 10% → 额外加分（默认 +5）。
"""
from dataclasses import dataclass
from typing import Optional

from . import params as P


@dataclass
class Metrics:
    symbol: str
    name: str
    industry: str
    close: float
    pb: Optional[float] = None
    pe: Optional[float] = None
    turnover: Optional[float] = None          # %
    dividend_yield: Optional[float] = None    # 预期年化股息率 %
    div_yoy: Optional[float] = None           # 分红同比 %
    payout_ratio: Optional[float] = None      # 分红率 %
    roe_3y: Optional[float] = None            # 近3年平均 %
    debt_ratio: Optional[float] = None        # 资产负债率 %
    fcf_cover: Optional[float] = None         # FCF/分红 倍
    ocf_to_np: Optional[float] = None         # 净现比 倍
    price_position: Optional[float] = None    # 位置% 
    pb_percentile: Optional[float] = None     # PB 五年分位 0~1
    div_gap_count: Optional[int] = None       # 分红断档年数
    no_recent_dividend: bool = False          # 近一年无分红（股息率归零剔除）
    np_yoy: Optional[float] = None            # 净利润同比 %
    is_bank: bool = False                     # 银行（橙杠豁免）
    is_regional_bank: bool = False            # 区域银行
    is_csoe: bool = False                     # 央企国企
    cont_div_years: Optional[int] = None      # 连续分红年数（价值白马门槛）
    cont_div_first_fy: Optional[int] = None   # 分红缓存最早财年（评估窗口判断）
    sustainable_yield: Optional[float] = None # 可持续股息率 %（近3年分红中位数或最低/当前总市值）
    yield_basis: Optional[str] = None         # 可持续股息率口径：median_3y / min_3y
    coverage_ocf: Optional[float] = None      # 近3年 OCF/分红中位数 覆盖倍数
    coverage_fcf: Optional[float] = None      # 近3年 FCF/分红中位数 覆盖倍数
    div_growth_cagr: Optional[float] = None   # 近3年每股股利 CAGR %
    div_growth_basis: Optional[str] = None    # div_cagr_3y / single_year_fallback
    np_growth_cagr: Optional[float] = None    # 近3年净利 CAGR %（扣非优先）
    np_growth_basis: Optional[str] = None     # deduct_non_recurring / net_profit_fallback / single_year_fallback
    np_growth_note: Optional[str] = None      # 回退净利润时注明"未用扣非，受非经常性损益影响"
    ocf_to_np_3y: Optional[float] = None      # 近3年净现比中位数
    np_ocf_basis: Optional[str] = None        # 银保不适用标 na_bank_insurance
    fcf_cover_basis: Optional[str] = None     # 银保不适用标 na_bank_insurance
    coverage_basis: Optional[str] = None      # 银保不适用标 na_bank_insurance
    pb_bonus_blocked_reason: Optional[str] = None  # PB低位加分被阻断的原因（不静默）
    revenue_cagr_3y: Optional[float] = None   # 近3年营收CAGR %（营收稳定性门槛）
    revenue_decline_flag: Optional[bool] = None  # 近4报告期≥3期营收同比下滑
    revenue_basis: Optional[str] = None       # revenue_unknown=营收数据缺失放行
    ocf_cover_div_3y: Optional[bool] = None   # 近3年OCF中位数≥分红总额中位数
    ocf_cover_basis: Optional[str] = None     # na=数据缺失放行 / na_bank_insurance=银保口径不适用
    growth_quality_flag: Optional[str] = None  # revenue_declining=减收增利（成长项减半）
    np_revenue_consistency: Optional[str] = None  # 净利/营收一致性：ok / revenue_declining / None未校验
    data_date: Optional[str] = None           # 五类缓存中最旧的刷新日期（数据截至）


def fundamentals_sound(roe_3y, div_yoy, coverage_ocf, coverage_fcf,
                       params: dict) -> bool:
    """基本面未恶化（标量版）：ROE 未低于阈值 ∩ 分红未降（有值时）∩ 覆盖未失守。

    ROE 缺失 → False（位置不参与分类，低分位不得单独视为安全边际）；
    分红/覆盖缺失不否定（ROE 为主确认）。
    """
    roe_min = float(params.get("position", {}).get(
        "roe_min", params.get("display", {}).get("roe_gold", 10.0)))
    if roe_3y is None or roe_3y < roe_min:
        return False
    if div_yoy is not None and div_yoy < 0:
        return False
    cov_min = float(params.get("value_gate", {}).get("coverage_min", 1.0))
    covs = [c for c in (coverage_ocf, coverage_fcf) if c is not None]
    if covs and max(covs) < cov_min:
        return False
    return True


def pb_bonus_block_reason(pb_pct, roe_3y, div_yoy, coverage_ocf, coverage_fcf,
                          params: dict):
    """PB 低位加分阻断原因（任务5收尾）：条件不满足时显式标记，不静默。

    返回原因字符串（加分被阻断）或 None（未阻断/位置缺失降级）。
    """
    rule = params.get("pb_percentile", {})
    if pb_pct is None or pb_pct > rule.get("low_pct", 0.10):
        return None
    if not params.get("position", {}).get("position_require_fundamentals", True):
        return None
    if not fundamentals_sound(roe_3y, div_yoy, coverage_ocf, coverage_fcf, params):
        roe_min = float(params.get("position", {}).get(
            "roe_min", params.get("display", {}).get("roe_gold", 10.0)))
        if roe_3y is None or roe_3y < roe_min:
            return "ROE低于阈值或缺失"
        if div_yoy is not None and div_yoy < 0:
            return "分红下降"
        return "覆盖失守"
    return None


def _fundamentals_sound(m: Metrics, params: dict) -> bool:
    """基本面未恶化：ROE 未低于阈值 ∩ 分红未降（有值时）∩ 覆盖未失守（有值时）。

    ROE 缺失 → False（位置不参与分类，低分位不得单独视为安全边际）；
    分红/覆盖缺失不否定（ROE 为主确认）。
    """
    return fundamentals_sound(m.roe_3y, m.div_yoy, m.coverage_ocf, m.coverage_fcf,
                              params)


def pb_percentile_bonus(m: Metrics, params: dict) -> int:
    """PB 处于历史最低 low_pct（默认10%）→ 额外加分（条件化）。

    低分位不得单独视为安全边际：position_require_fundamentals=true（默认）时，
    仅当基本面未恶化（ROE未降∩分红未降∩覆盖达标）才加分；
    位置数据缺失（pb_percentile=None）→ 降级为不参与，不加不报错。
    """
    rule = params.get("pb_percentile", {})
    v = m.pb_percentile
    if v is None:
        return 0
    if v > rule.get("low_pct", 0.10):
        return 0
    if params.get("position", {}).get("position_require_fundamentals", True) \
            and not _fundamentals_sound(m, params):
        return 0
    return rule.get("points", 0)


def coverage_stability_bonus(m: Metrics, params: dict) -> int:
    """分红覆盖稳定性（阶段3失效项替换）：多年现金流覆盖达标 → 原分红率分值。

    替换"分红有边界/分红率"单年评分项（硬门槛后区分度低），基于任务2的
    多年覆盖倍数（coverage_ocf/fcf 任一 ≥ coverage_min）；不达标或缺失 → 0
    （缺失不当 0 分：本项为加分项，缺失即不加）。
    阶段4收尾裁决：银保覆盖稳定性**同口径计分**（覆盖能算出的项不豁免，
    豁免只应用于"确实算不出"）；净现比豁免保留（行级 np_ocf_basis =
    na_bank_insurance）；FCF覆盖已移除独立评分（阶段6最终拍板）。
    """
    cov_min = float(params.get("value_gate", {}).get("coverage_min", 1.0))
    covs = [c for c in (m.coverage_ocf, m.coverage_fcf) if c is not None]
    if not covs or max(covs) < cov_min:
        return 0
    return int(params.get("coverage_stability", {}).get("points", 6))


def growth_consistency_flag(m: Metrics, params: dict) -> Optional[str]:
    """净利成长营收一致性校验（strategy-step7）：净利CAGR>0 且 营收CAGR<0
    → "revenue_declining"（减收增利，成长项得分减半）；营收缺失 → None不校验。
    """
    np_cagr = getattr(m, "np_growth_cagr", None)
    rev_cagr = getattr(m, "revenue_cagr_3y", None)
    if np_cagr is not None and np_cagr > 0 and rev_cagr is not None and rev_cagr < 0:
        return "revenue_declining"
    return None


def _np_growth_label(params: dict) -> Optional[str]:
    """净利成长评分项的标签（key=np_yoy 的 label），未配置返回 None。"""
    for item in params.get("bonus", []):
        if item.get("key") == "np_yoy":
            return item.get("label")
    return None


def total_score(m: Metrics, params: dict) -> dict:
    """主入口：加分明细（含 PB 分位额外加分）、扣分明细与总分。"""
    if params.get("stale_rule_mode", "replace") == "replace":
        # 失效项替换（阶段3）："分红有边界/分红率"单年评分区分度低，
        # 改为分红覆盖稳定性（多年现金流覆盖），权重沿用原规则分值
        import copy
        p2 = copy.deepcopy(params)
        p2["bonus"] = [r for r in p2.get("bonus", [])
                       if r.get("key") != "payout_ratio"]
        detail = P.compute_bonus(m, p2)
        cs = coverage_stability_bonus(m, params)
        if cs:
            detail["分红覆盖稳定性"] = cs
    else:
        detail = P.compute_bonus(m, params)
    extra = pb_percentile_bonus(m, params)
    if extra:
        label = params.get("pb_percentile", {}).get("label", "PB历史低位")
        detail[label] = extra
    # 净利成长营收一致性（strategy-step7）：减收增利 → 成长项得分减半并标记；
    # 只在该项内做校验，不动净现比/分红/权重结构
    gc = params.get("growth_consistency", {})
    if gc.get("enabled", False):
        flag = growth_consistency_flag(m, params)
        if flag:
            label = _np_growth_label(params)
            if label and detail.get(label):
                factor = float(gc.get("penalty_factor", 0.5))
                detail[label] = round(detail[label] * factor, 2)
                m.growth_quality_flag = flag
    deductions = P.compute_deductions(m, params)
    # 扣分合计上限（阶段3）：防止扣分把总分压到无意义区间，0=不限
    ded_cap = int(params.get("deduct_cap", 20))
    if ded_cap:
        ded_sum = sum(v for _, v in deductions)
        if ded_sum < -ded_cap:
            deductions = deductions + [("扣分上限", -ded_cap - ded_sum)]
    # 现金流质量扣分（可配置，默认 0 = 只打标不扣分）
    cf = params.get("cashflow_quality", {})
    if cf.get("deduct", 0) and _cashflow_bad(m, params):
        detail[cf["tag"]] = cf["deduct"]
    total = sum(detail.values()) + sum(v for _, v in deductions)
    return {"detail": detail, "deductions": deductions,
            "total": total, "bonus_max": P.bonus_max(params, m)}


def _cashflow_bad(m: Metrics, params: dict) -> bool:
    """「经营性现金流净额 / 净利润」低于阈值 → 现金流质量不达标。"""
    cf = params.get("cashflow_quality", {})
    if m.ocf_to_np is None:
        return False
    if cf.get("exempt_banks") and m.is_bank:
        return False
    return m.ocf_to_np < cf.get("min_ocf_to_np", 0.8)
