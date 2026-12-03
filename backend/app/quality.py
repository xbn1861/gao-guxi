# -*- coding: utf-8 -*-
"""质量白马池：独立筛选+打分+门槛（12-03 拍板）。不碰收息池/成长池的 scoring/classifier/snapshot 门槛链。

定位：选"质量极高、估值不便宜也能接受"的白马——核心看 ROE 和盈利质量，不卡低PB、不卡高股息。
参数全在 strategy_params.json 的 quality 段，禁止硬编码。
"""
import logging
import re

import pandas as pd

log = logging.getLogger(__name__)

# 夕阳行业黑名单复用 growth 同源（vetoes.industry_blacklist），主板=60/00 开头
_MAINBOARD = re.compile(r"^(60|00)")


def quality_candidates(spot: pd.DataFrame, params: dict) -> pd.DataFrame:
    """第一段·基础海选：沪深主板、剔ST/黑名单、成交额、PB≤5、PE 0~40、不卡换手。"""
    qcfg = params.get("quality", {})
    if spot is None or spot.empty:
        return pd.DataFrame()
    cand = spot[spot["symbol"].astype(str).str.zfill(6).str.match(_MAINBOARD)].copy()
    cand = cand[~cand["name"].str.contains("ST", na=False)]
    vetoes = params.get("vetoes", {}).get("industry_blacklist", [])
    if vetoes:
        blacklisted = cand["industry"].fillna("").apply(
            lambda x: any(k in x for k in vetoes))
        cand = cand[~blacklisted]
    if "amount" in cand.columns:
        amt = pd.to_numeric(cand["amount"], errors="coerce")
        cand = cand[amt.isna() | (amt >= qcfg.get("amount_min", 5_000_000))]
    cand = cand[cand["pb"].fillna(9) <= qcfg.get("pb_max", 5.0)]
    cand = cand[(cand["pe"].fillna(0) > 0)
                & (cand["pe"].fillna(0) <= qcfg.get("pe_max", 40.0))]
    return cand


def _num(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _cagr(first, last):
    first, last = _num(first), _num(last)
    if not first or not last or first <= 0 or last <= 0:
        return None
    return ((last / first) ** 0.5 - 1) * 100.0


def quality_metrics(r, fin_df, div_df, qcfg) -> dict:
    """单只股票质量白马指标（缺失降级标注，不编造）。"""
    annual = fin_df[fin_df["报告期"].astype(str).str.contains("12-31", na=False)] \
        .sort_values("报告期") if fin_df is not None and not fin_df.empty else pd.DataFrame()
    recs = annual.tail(3).to_dict("records")

    roe_3y = [v for v in (_num(x.get("净资产收益率")) for x in recs) if v is not None]

    np_cagr = _cagr(recs[0]["净利润"], recs[-1]["净利润"]) if len(recs) >= 2 else None
    np_cagr = round(np_cagr, 2) if np_cagr is not None else None
    rev_cagr = _cagr(recs[0]["营业总收入"], recs[-1]["营业总收入"]) if len(recs) >= 2 else None
    rev_cagr = round(rev_cagr, 2) if rev_cagr is not None else None
    rev_yoy = [x.get("营业总收入同比增长率") for x in recs]
    rev_yoy = [v for v in rev_yoy if v is not None]

    # 扣非：CAGR 与 扣非/净利 3年中位
    ded_cagr = None
    ded_ratios = []
    for x in recs:
        np_v, ded_v = _num(x.get("净利润")), _num(x.get("扣非净利润"))
        if np_v and np_v > 0 and ded_v is not None:
            ded_ratios.append(ded_v / np_v)
    if len(recs) >= 2:
        d0, d1 = _num(recs[0].get("扣非净利润")), _num(recs[-1].get("扣非净利润"))
        if d0 and d1 and d0 > 0:
            ded_cagr = _cagr(d0, d1)
            ded_cagr = round(ded_cagr, 2) if ded_cagr is not None else None
    ded_ratio_median = round(sorted(ded_ratios)[len(ded_ratios) // 2], 3) if ded_ratios else None

    # 净现比 3年中位（每股经营现金流 ÷ 基本每股收益）
    ocf_ratios = []
    for x in recs:
        e, o = _num(x.get("基本每股收益")), _num(x.get("每股经营现金流"))
        if e and e > 0 and o is not None:
            ocf_ratios.append(o / e)
    ocf_ratio_median = round(sorted(ocf_ratios)[len(ocf_ratios) // 2], 3) if ocf_ratios else None

    # 分红：连续分红年数 / 分红率（每股股利÷每股收益，年报行）/ 股息率均值（缓存小数→%）
    cont_div_years = 0
    payouts = []
    div_yields = []
    if div_df is not None and not div_df.empty:
        d = div_df.copy()
        d["年"] = d["报告期"].astype(str).str[:4]
        cont_div_years = d["年"].nunique()
        da = d[d["报告期"].astype(str).str.contains("12-31", na=False)]
        for _, row in da.iterrows():
            try:
                dv, e = float(row.get("每股股利")), float(row.get("每股收益"))
                if dv is not None and e and e > 0:
                    payouts.append(dv / e * 100.0)
            except (TypeError, ValueError):
                continue
            y = row.get("现金分红-股息率")
            if y is not None:
                div_yields.append(float(y) * 100.0)
    payout_median = round(sorted(payouts)[len(payouts) // 2], 2) if payouts else None
    div_yield_avg = round(sum(div_yields) / len(div_yields), 2) if div_yields else None

    np_negative = any((_num(x.get("净利润")) or 0) < 0 for x in recs) if recs else None
    rev_deep_decline = any(v < qcfg.get("revenue_decline_max", -10.0) for v in rev_yoy) \
        if rev_yoy else None

    return {
        "roe_3y": roe_3y, "roe_data_missing": not roe_3y,
        "revenue_cagr_3y": rev_cagr, "np_cagr_3y": np_cagr,
        "ded_cagr_3y": ded_cagr, "ded_ratio_median": ded_ratio_median,
        "ded_data_missing": ded_ratio_median is None,
        "ocf_ratio_median": ocf_ratio_median,
        "ocf_data_missing": ocf_ratio_median is None,
        "cont_div_years": cont_div_years,
        "div_data_missing": div_df is None or div_df.empty,
        "payout_median": payout_median,
        "div_yield_avg": div_yield_avg,
        "np_negative": np_negative,
        "rev_deep_decline": rev_deep_decline,
        "financial_data_missing": not recs,
    }


def quality_gate_pass(g: dict, qcfg: dict) -> tuple:
    """硬门槛判定 → (是否通过, 未通过原因列表)。分红数据缺失放行+标记（12-03 拍板）。"""
    fails = []
    if g.get("financial_data_missing"):
        fails.append("财务数据缺失")
        return False, fails
    # 1. ROE：近3年每年≥15%（每年均需达标，不取平均）
    if not g["roe_3y"]:
        fails.append("ROE数据缺失")
    elif any(v < qcfg.get("roe_min", 15.0) for v in g["roe_3y"]):
        fails.append("某年ROE<15%")
    # 2/3. 营收、净利 CAGR > 0
    if g["revenue_cagr_3y"] is None or g["revenue_cagr_3y"] <= qcfg.get("revenue_cagr_min", 0.0):
        fails.append("营收负增长")
    if g["np_cagr_3y"] is None or g["np_cagr_3y"] <= qcfg.get("np_cagr_min", 0.0):
        fails.append("净利CAGR<=0")
    # 4. 分红：连续≥5年 + 分红率30~70%；缺失放行+标记（12-03 拍板）
    if g["div_data_missing"]:
        fails.append("分红数据缺失(放行)")
    else:
        if g["cont_div_years"] < qcfg.get("cont_div_years_min", 5):
            fails.append("连续分红<5年")
        pm = g["payout_median"]
        if pm is not None and not (qcfg.get("payout_min", 30.0) <= pm <= qcfg.get("payout_max", 70.0)):
            fails.append("分红率超30~70%")
    # 5. 盈利质量
    if g["ded_cagr_3y"] is None or g["ded_cagr_3y"] <= 0:
        fails.append("扣非CAGR<=0")
    if g["ded_ratio_median"] is not None and \
            g["ded_ratio_median"] < qcfg.get("deduct_ratio_min", 0.7):
        fails.append("扣非占比<0.7")
    # 6. 现金流
    if g["ocf_ratio_median"] is not None and \
            g["ocf_ratio_median"] < qcfg.get("ocf_to_np_min", 0.8):
        fails.append("净现比<0.8")
    # 7. 排除项
    if g["np_negative"]:
        fails.append("某年净利润为负")
    if g["rev_deep_decline"]:
        fails.append("营收同比<-10%")
    ok = not any("放行" not in f for f in fails)  # 放行标记不算出局
    return ok, fails


def quality_score(g: dict, qcfg: dict) -> dict:
    """独立 100 分制打分（缺失项跳过分母，缺失≠0分）。"""
    items, denominator = {}, 0.0

    def add(name, pts, full):
        nonlocal denominator
        denominator += full
        items[name] = pts

    roes = g["roe_3y"]
    if roes:
        avg = sum(roes) / len(roes)
        roe_pts = 20 if avg >= 25 else 16 if avg >= 20 else 12 if avg >= 15 else 6
        if len(roes) >= 2:
            mean = avg
            vol = (sum((v - mean) ** 2 for v in roes) / len(roes)) ** 0.5
            if vol <= qcfg.get("roe_vol_low", 5.0):
                roe_pts += 3
        add("ROE水平与稳定性", min(roe_pts, 20), 20)
    dr = g["ded_ratio_median"]
    if dr is not None:
        q_pts = 15 if dr >= 0.9 else 12 if dr >= 0.8 else 8 if dr >= 0.7 else 3
        if g["ocf_ratio_median"] is not None and g["ocf_ratio_median"] >= 1.2:
            q_pts += 5
        add("盈利质量", min(q_pts, 15), 15)
    rc = g["revenue_cagr_3y"]
    if rc is not None:
        add("成长稳健性", 15 if rc >= 15 else 12 if rc >= 10 else 8 if rc >= 5 else 5, 15)
    cd = g["cont_div_years"]
    if cd:
        d_pts = 15 if cd >= 15 else 12 if cd >= 10 else 8 if cd >= 5 else 3
        pm = g["payout_median"]
        if pm is not None and qcfg.get("payout_min", 30.0) <= pm <= qcfg.get("payout_max", 70.0):
            d_pts += 3
        add("分红持续性", min(d_pts, 15), 15)
    pe = g.get("pe")
    if pe is not None:
        v_pts = 15 if pe <= 15 else 12 if pe <= 20 else 8 if pe <= 30 else 5
        if g.get("pb") is not None and g["pb"] <= 2:
            v_pts += 3
        add("估值合理性", min(v_pts, 15), 15)
    dy = g["div_yield_avg"]
    if dy is not None:
        add("股息水平", 10 if dy >= 4 else 7 if dy >= 3 else 4 if dy >= 2 else 2, 10)

    bonus = 0
    soe_keys = qcfg.get("soe_name_keywords", [])
    if any(k in g.get("name", "") for k in soe_keys):
        bonus += qcfg.get("bonus_soe", 5)  # 行业地位：央企国企（参数化名单）

    deductions = 0
    if roes and any(v < qcfg.get("roe_min", 15.0) for v in roes):
        deductions += 5
    if g["revenue_cagr_3y"] is not None and g["revenue_cagr_3y"] < 0:
        deductions += 5
    pm = g["payout_median"]
    if pm is not None and not (qcfg.get("payout_min", 30.0) <= pm <= qcfg.get("payout_max", 70.0)):
        deductions += 5
    if g["ocf_ratio_median"] is not None and \
            g["ocf_ratio_median"] < qcfg.get("ocf_to_np_min", 0.8):
        deductions += 5
    if g["ded_ratio_median"] is not None and \
            g["ded_ratio_median"] < qcfg.get("deduct_ratio_min", 0.7):
        deductions += 5
    deductions = max(deductions, -20)

    total = round(sum(items.values()) + bonus - deductions, 1)
    return {"score": total, "denominator": denominator, "detail": items, "bonus": bonus}


def build_quality_pool(spot: pd.DataFrame, params: dict) -> dict:
    """主入口：海选 → 逐股指标 → 硬门槛 → 打分排名。返回 {passed, near_miss, candidates}。"""
    qcfg = params.get("quality", {})
    if not qcfg.get("enabled", False):
        return {"passed": [], "near_miss": [], "pending_div": [], "candidates": 0}
    cand = quality_candidates(spot, params)
    log.info("质量白马池海选 %d 只", len(cand))
    passed, near_miss, pending_div = [], [], []
    for _, r in cand.iterrows():
        symbol = str(r["symbol"]).zfill(6)
        try:
            fin_df = _load_cache("financial", symbol)
            div_df = _load_cache("dividend", symbol)
        except Exception as e:
            log.warning("质量白马[%s] 缓存读取失败: %s", symbol, e)
            continue
        g = quality_metrics(r, fin_df, div_df, qcfg)
        ok, fails = quality_gate_pass(g, qcfg)
        sc = quality_score({**g, "name": str(r["name"]), "pe": _f(r.get("pe")),
                            "pb": _f(r.get("pb"))}, qcfg)
        row = {
            "symbol": symbol, "name": str(r["name"]),
            "industry": str(r.get("industry") or ""),
            "close": _f(r.get("close")), "pe": _f(r.get("pe")), "pb": _f(r.get("pb")),
            **g, **sc, "fails": fails, "gate_pass": ok,
        }
        if ok:
            # 12-03 拍板：分红缺失放行的股票不进正式池，单独待补分红观察名单
            if any("放行" in f for f in fails):
                pending_div.append(row)
            else:
                passed.append(row)
        else:
            row["fail_cnt"] = len([f for f in fails if "放行" not in f])
            near_miss.append(row)
    passed.sort(key=lambda x: x["score"], reverse=True)
    for i, row in enumerate(passed, 1):
        row["quality_rank"] = i
    pending_div.sort(key=lambda x: x["score"], reverse=True)
    near_miss.sort(key=lambda x: (-x["score"], x.get("fail_cnt", 9)))
    return {"passed": passed, "near_miss": near_miss[:10],
            "pending_div": pending_div, "candidates": len(cand)}


def _f(v):
    try:
        return round(float(v), 2) if v is not None else None
    except (TypeError, ValueError):
        return None


def _load_cache(kind: str, symbol: str):
    """只读缓存文件（build 期不触发拉取，填充是 populate_cache 的职责）。"""
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "cache" / kind / f"{symbol}.json"
    if not p.exists():
        return None
    try:
        rows = json.load(open(p)).get("rows", [])
        return pd.DataFrame.from_records(rows) if rows else None
    except Exception:
        return None
