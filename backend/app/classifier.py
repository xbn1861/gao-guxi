# -*- coding: utf-8 -*-
"""门槛判定、打标、三池分类与操作建议（参数驱动版）。

所有阈值来自 strategy_params.json；「异常高息」「现金流恶化」「分红断档」
等防价值陷阱规则也全部由配置驱动，代码只实现通用求值。
"""
from typing import Optional, Tuple

from . import params as P
from .scoring import Metrics

# 池别常量
POOL_ZANGU = "攒股池"
POOL_NEARLY = "差一点·等达标"
POOL_QUALITY = "优质公司·等好价"
POOL_NONE = "未入池"


def check_gates(m: Metrics, params: dict) -> dict:
    """四大门槛（PB/PE/换手/股息率），阈值与算子全部来自配置。"""
    return P.check_gates(m, params)


def build_tags(m: Metrics, params: dict) -> Tuple[list, list]:
    """打标。返回 (tags, alerts)。

    tags: 国/区/红减/橙杠/红降/异常高息/现金流恶化
    alerts: 需要警报的描述（如异常高息的触发原因）
    """
    tags, alerts = [], []
    if m.is_csoe:
        tags.append("国")
    if m.is_regional_bank:
        tags.append("区")
    if m.div_yoy is not None and m.div_yoy <= -30:
        tags.append("红减")
    if m.debt_ratio is not None and m.debt_ratio > 75 and not m.is_bank:
        tags.append("橙杠")
    if m.np_yoy is not None and m.np_yoy < 0:
        tags.append("红降")

    # 剔除「假高息」：股息率异常偏高 + 静态市盈率极高/缺失
    # （大概率卖资产分红或股价暴跌），必须打标、警报并禁止进入攒股池
    fy = params.get("vetoes", {}).get("fake_high_yield", {})
    if m.dividend_yield is not None and m.dividend_yield > fy.get("div_yield_min", 15.0) \
            and (m.pe is None or m.pe > fy.get("pe_min", 60.0)):
        tags.append(fy.get("tag", "异常高息"))
        alerts.append(
            f"异常高息：股息率{m.dividend_yield}% > {fy.get('div_yield_min', 15)}%"
            f" 且 PE{'缺失' if m.pe is None else m.pe}，疑似卖资产分红或股价暴跌")

    # 现金流质量：经营现金流净额/净利润 < 阈值 → 防止借钱分红
    cf = params.get("cashflow_quality", {})
    if m.ocf_to_np is not None and m.ocf_to_np < cf.get("min_ocf_to_np", 0.8) \
            and not (cf.get("exempt_banks") and m.is_bank):
        tags.append(cf.get("tag", "现金流恶化"))

    # 分红断档
    dg = params.get("vetoes", {}).get("div_gap", {})
    if m.div_gap_count and m.div_gap_count >= 1:
        tags.append(f"断档{m.div_gap_count}年")

    # 疑似特别分红：单年分红率>100% 或 分红同比>100%（数据展示用，不作为硬门槛）
    ssd = params.get("vetoes", {}).get("suspicious_special_dividend", {})
    if ssd and ((m.payout_ratio is not None and m.payout_ratio > ssd.get("payout_max", 100))
                or (m.div_yoy is not None and m.div_yoy > ssd.get("div_yoy_max", 100))):
        tags.append(ssd.get("tag", "疑似特别分红"))
    return tags, alerts


def classify(m: Metrics, gates: dict, params: dict) -> Tuple[str, str]:
    """三池分类（含一票否决）。返回 (池别, 说明)。"""
    vetoes = params.get("vetoes", {})
    if m.industry in vetoes.get("industry_blacklist", []):
        return POOL_NONE, "夕阳行业一票否决"
    if m.no_recent_dividend and vetoes.get("no_recent_dividend", {}).get("exclude", True):
        return POOL_NONE, "近一年无分红，股息率归零剔除"
    fy = vetoes.get("fake_high_yield", {})
    if any("异常高息" in t for t in build_tags(m, params)[0]):
        return POOL_NONE, "异常高息，禁止进入攒股池"

    failed = [k for k, ok in gates.items() if not ok]
    if not failed:
        dg = vetoes.get("div_gap", {})
        if m.div_gap_count and dg.get("exclude_from_pool", False) \
                and m.div_gap_count >= 1:
            return POOL_NONE, f"分红断档{m.div_gap_count}年，踢出攒股池"
        return POOL_ZANGU, "四大门槛全中"
    if len(failed) == 1:
        return POOL_NEARLY, f"差一项：{failed[0]}"

    q = params.get("pools", {}).get("quality", {})
    if (m.pb is not None and m.pb > q.get("pb_min", 1.0)
            and m.pe is not None and 0 < m.pe <= q.get("pe_max", 25.0)
            and m.debt_ratio is not None and m.debt_ratio < q.get("debt_max", 35.0)
            and m.np_yoy is not None and m.np_yoy > q.get("np_yoy_min", 0.0)):
        return POOL_QUALITY, "质地优，等好价"
    return POOL_NONE, f"未达标{len(failed)}项"


def group_of(industry, group_map: dict):
    """行业 → 分组名（rank_group_map 键，如 银行/保险）；未命中 → 其他。

    行业缺失（None/空/unknown）→ None（分组退化，回退全体排名）。
    """
    if not industry or str(industry) == "unknown":
        return None
    for gname, keys in (group_map or {}).items():
        if any(k in str(industry) for k in keys):
            return gname
    return "其他"


def rank_groups(rows: list, params: dict) -> list:
    """分组排名框架：行业可得时按分组归一化排名，行业缺失回退全体排名。

    rows 须已按综合分降序。行级新增 rank_in_group（组内排名 1..n）与
    rank_basis（分组名，行业缺失时 overall_fallback）。就地修改并返回 rows。
    分组规则参数化（rank_group_map），默认保守：银行/保险/其他。
    """
    group_map = params.get("rank_group_map", {})
    groups: dict = {}
    for i, r in enumerate(rows, 1):
        g = group_of(r.get("industry"), group_map)
        if g is None:
            # 行业缺失：回退全体排名（overall_fallback），不当 0 分不报错
            r["rank_in_group"] = i
            r["rank_basis"] = "overall_fallback"
        else:
            r["rank_basis"] = g
            groups.setdefault(g, []).append(i)
    for idxs in groups.values():
        for rank, i in enumerate(idxs, 1):
            rows[i - 1]["rank_in_group"] = rank
    return rows


def position_advice(pool: str, pos: Optional[float], params: dict) -> str:
    """位置建议（阈值来自配置）：攒股池 ≤batch 从容分批；≥wait 等回调。"""
    pos_cfg = params.get("position", {})
    if pool == POOL_ZANGU:
        if pos is not None and pos <= pos_cfg.get("batch", 40.0):
            return "从容分批"
        if pos is not None and pos >= pos_cfg.get("wait", 90.0):
            return "等回调"
        return "持有观察"
    if pool == POOL_QUALITY:
        return f"低位≤{pos_cfg.get('batch', 40.0):.0f}%买入，单只≤5%"
    return "--"
