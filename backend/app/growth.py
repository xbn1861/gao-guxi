# -*- coding: utf-8 -*-
"""成长池（高股息+成长性）：独立筛选+打分，与收息池并行不混算（12-03 拍板）。

不复用收息池的门槛链/scoring/classifier；仅 import cleaner 的纯计算函数。
定位：求进——股息3%+成长10%+估值合理；收息池定位：求稳——低估值收息。
"""
import logging

import pandas as pd

from . import cleaner

log = logging.getLogger(__name__)


# ---------- 第一段：基础海选（估值条件独立于收息池） ----------

def growth_candidates(spot: pd.DataFrame, params: dict) -> pd.DataFrame:
    """成长池基础海选：主板 60|00 · 剔ST/黑名单 · PE_TTM>0 且≤pe_max ·
    PB≤growth_pb_max · 成交额≥amount_min · 换手不作硬约束（成长股换手高属正常）。"""
    g = params.get("growth", {})
    ind = spot["industry"].fillna("")
    blacklist = set(params.get("vetoes", {}).get("industry_blacklist", []))
    blacklisted = ind.apply(lambda x: any(k in x for k in blacklist))
    cand = spot[
        (spot["pb"].fillna(9) <= g.get("pb_max", 2.5))
        & (spot["pe"].fillna(0) > 0)
        & (spot["pe"].fillna(0) <= g.get("pe_max", 20.0))
        & (~blacklisted)
    ]
    if params.get("skip_st", True):
        cand = cand[~cand["name"].str.contains("ST")]
    if "amount" in spot.columns:
        amt = pd.to_numeric(spot["amount"], errors="coerce").reindex(cand.index)
        cand = cand[amt.isna() | (amt >= g.get("amount_min", 5000000.0))]
    cand = cand[cand["close"].notna() & (cand["close"] > 0)]
    return cand[cand["symbol"].astype(str).str.zfill(6).str.match(r"^(60|00)")]


# ---------- 第二段：指标计算 ----------

def _annual_by_year(df, col):
    """年报口径 → {年: 值}（最新在后），列/值缺失忽略。"""
    if df is None or df.empty or col is None:
        return {}
    rows = df[df["报告期"].astype(str).str.contains("12-31", na=False)]
    out = {}
    for _, r in rows.iterrows():
        v = r.get(col)
        if v is not None:
            out[str(r["报告期"])[:4]] = v
    return out


def _cagr(first, last):
    if not first or not last or first <= 0 or last <= 0:
        return None
    return ((last / first) ** 0.5 - 1) * 100.0


def growth_metrics(r, fin_df, div_df, gcfg) -> dict:
    """单只股票成长池指标（缺失降级标注，不编造）。"""
    g = gcfg
    np_by_year = _annual_by_year(fin_df, "净利润")
    yoy_by_year = _annual_by_year(fin_df, "净利润同比增长率")
    ded_by_year = _annual_by_year(fin_df, "扣非净利润")
    rev_by_year = _annual_by_year(fin_df, "营业总收入")

    years = sorted(np_by_year.keys())
    last3 = years[-3:]
    # 近3年每年净利润同比（年报口径）
    np_yoy_3y = [yoy_by_year.get(y) for y in last3]
    np_yoy_3y = [v for v in np_yoy_3y if v is not None]
    # 净利CAGR（复用 cleaner：扣非齐全优先口径）
    np_cagr = cleaner.np_growth_stats(fin_df, years=3).get("cagr")
    # 营收CAGR
    rev = cleaner.revenue_stability_stats(fin_df, cagr_years=3, decline_periods=4)
    rev_cagr = rev.get("cagr")
    # 扣非：占比（最新年度）与 CAGR
    ded_ratio, ded_cagr = None, None
    if years:
        y = years[-1]
        np_v, ded_v = np_by_year.get(y), ded_by_year.get(y)
        if np_v and np_v > 0 and ded_v is not None:
            ded_ratio = round(ded_v / np_v, 3)
        cagr_years = sorted(ded_by_year.keys())
        if len(cagr_years) >= 3:
            ded_cagr = _cagr(ded_by_year[cagr_years[-3]], ded_by_year[cagr_years[-1]])
    # 最新季度净利润同比（最新报告期行）
    latest_q_yoy = None
    if fin_df is not None and not fin_df.empty:
        srt = fin_df.sort_values("报告期")
        ys = [v for v in srt.get("净利润同比增长率", pd.Series(dtype=object)).tolist()
              if v is not None]
        if ys:
            latest_q_yoy = ys[-1]
    # 近3年每年股息率（dividend 缓存「现金分红-股息率」按年合计）
    div_yields = {}
    if div_df is not None and not div_df.empty:
        d = div_df.copy()
        d["年"] = d["报告期"].astype(str).str[:4]
        for y, grp in d.groupby("年"):
            vals = [float(v) * 100.0 for v in grp["现金分红-股息率"] if v is not None]
            if vals:
                div_yields[y] = round(sum(vals), 2)
    div_yields_3y = [div_yields[y] for y in sorted(div_yields.keys())[-3:]]
    # 连续分红年数（分红记录覆盖的年跨度）
    cont_div_years = len(div_yields)
    # 净现比3年中位（每股经营现金流 ÷ 基本每股收益，盈利质量项用）
    ocf_ratio = None
    if fin_df is not None and not fin_df.empty:
        srt = fin_df.sort_values("报告期")
        ratios = []
        for _, row in srt.iterrows():
            ocf, eps = row.get("每股经营现金流"), row.get("基本每股收益")
            try:
                eps_f, ocf_f = float(eps), float(ocf)
                if eps_f and eps_f > 0 and ocf is not None:
                    ratios.append(ocf_f / eps_f)
            except (TypeError, ValueError):
                continue
        if len(ratios) >= 3:
            ratios.sort()
            ocf_ratio = round(ratios[len(ratios) // 2], 2)
    # 低基数排除：最新年度净利润（亿）
    last_np = np_by_year.get(years[-1]) if years else None
    min_np = last_np / 1e8 if last_np else None
    # PEG：PE_TTM ÷ 净利CAGR（分母为负/缺失不适用——已被净利CAGR门槛排除）
    pe_ttm = float(r.get("pe")) if r.get("pe") is not None else None
    peg = round(pe_ttm / np_cagr, 2) if pe_ttm and np_cagr and np_cagr > 0 else None

    return {
        "np_cagr_3y": np_cagr, "rev_cagr_3y": rev_cagr,
        "np_yoy_3y": np_yoy_3y, "latest_q_yoy": latest_q_yoy,
        "div_yields_3y": div_yields_3y, "div_data_missing": not div_yields_3y,
        "ded_ratio": ded_ratio, "ded_cagr": ded_cagr,
        "ded_data_missing": ded_ratio is None,
        "np_ocf_ratio_3y": ocf_ratio,
        "peg": peg, "min_np": min_np, "cont_div_years": cont_div_years,
    }


# ---------- 硬门槛 ----------

def growth_gate_pass(g: dict, gcfg: dict) -> tuple:
    """硬门槛判定 → (是否通过, 未通过原因列表)。缺失≠误杀：股息/扣非数据缺失放行+标记。"""
    fails = []
    # 1. 股息门槛（12-03 拍板方案1b）：近3年至少 div_min_years 年股息率≥3%；
    #    数据缺失=无法验证高股息（定义性门槛）→ 出局
    if g["div_data_missing"]:
        fails.append("股息数据缺失")
    else:
        mode = g.get("div_gate_mode", "at_least_n")
        min_y = g.get("div_yield_min", 3.0)
        n_years = g.get("div_min_years", 2)
        if mode == "each":
            ok_div = all(v >= min_y for v in g["div_yields_3y"])
        else:  # at_least_n：至少 N 年达标（防一次性高分红）
            ok_div = sum(1 for v in g["div_yields_3y"] if v >= min_y) >= n_years
        if not ok_div:
            fails.append("股息率≥%s%%不足%d年" % (min_y, n_years))
    # 2. 成长门槛
    if g["np_cagr_3y"] is None or g["np_cagr_3y"] < g.get("np_cagr_min", 10.0):
        fails.append("净利CAGR<10%")
    if g.get("np_yoy_positive", True) and (
            len(g["np_yoy_3y"]) < 3 or any(v <= 0 for v in g["np_yoy_3y"])):
        fails.append("某年净利负增长")
    if g.get("latest_q_yoy_positive", True) and (
            g["latest_q_yoy"] is None or g["latest_q_yoy"] <= 0):
        fails.append("最新季净利负增长")
    # 3. 营收一致性
    if g["rev_cagr_3y"] is None or g["rev_cagr_3y"] <= g.get("revenue_cagr_min", 0.0):
        fails.append("营收负增长")
    # 4. 盈利质量：扣非CAGR>0 且 占比≥0.7；扣非缺失放行+标记
    if g["ded_data_missing"]:
        fails.append("扣非数据缺失(放行)")
    else:
        if g["ded_cagr"] is None or g["ded_cagr"] <= 0:
            fails.append("扣非CAGR<0")
        if (g["ded_ratio"] is None
                or g["ded_ratio"] < g.get("deduct_ratio_min", 0.7)):
            fails.append("扣非占比<0.7")
    # 5. 低基数排除
    if g["min_np"] is None or g["min_np"] < float(gcfg.get("min_np", 1.0)):
        fails.append("净利润<1亿(低基数)")
    # 6. PEG：PE_TTM ÷ 净利CAGR ≤1.5（分母为负/缺失已被净利CAGR门槛排除）
    if g["peg"] is None or g["peg"] > g.get("peg_max", 1.5):
        fails.append("PEG>1.5")
    hard_fails = [f for f in fails if "放行" not in f]
    return (not hard_fails), fails


# ---------- 第三段：独立打分（满分100，缺失剔除分母，不与收息池混算） ----------

def growth_score(g: dict, gcfg: dict) -> dict:
    score_cfg = gcfg.get("score", {})
    items = {}
    denominator = 100.0
    # 股息持续性 15：3年股息率 最小/最大 比值（稳定性）
    y = g["div_yields_3y"]
    if len(y) >= 3 and max(y) > 0:
        ratio = min(y) / max(y)
        s = score_cfg.get("div_stability", {})
        items["股息持续性"] = (15 if ratio >= s.get("ratio_high", 0.8)
                            else 10 if ratio >= s.get("ratio_mid", 0.6) else 6)
    else:
        denominator -= 15
    # 股息水平 15：3年平均股息率
    if len(y) >= 3:
        avg = sum(y) / len(y)
        items["股息水平"] = (15 if avg >= 5 else 12 if avg >= 4 else 8)
    else:
        denominator -= 15
    # 净利润成长 25
    c = g["np_cagr_3y"]
    if c is not None:
        items["净利成长"] = (25 if c >= 30 else 20 if c >= 20
                          else 15 if c >= 15 else 10 if c >= 10 else 0)
    # 成长稳定性 15：每年正增长且波动率低（净利同比标准差）
    yoy = g["np_yoy_3y"]
    if len(yoy) >= 3:
        mean = sum(yoy) / len(yoy)
        std = (sum((v - mean) ** 2 for v in yoy) / len(yoy)) ** 0.5
        items["成长稳定性"] = 15 if std <= 10 else 10 if std <= 20 else 6
    # 营收成长一致性 10
    rc = g["rev_cagr_3y"]
    if rc is not None and rc > 0:
        items["营收一致性"] = 10 if rc >= 10 else 7
    # 盈利质量 10：扣非占比≥0.9→6 + 净现比3年中位≥0.8→4
    if not g["ded_data_missing"] and g["ded_ratio"] is not None:
        q = 0
        if g["ded_ratio"] >= score_cfg.get("quality_high_ratio", 0.9):
            q += 6
        ocf_ratio = g.get("np_ocf_ratio_3y")
        if ocf_ratio is not None and ocf_ratio >= 0.8:
            q += 4
        items["盈利质量"] = q
    else:
        denominator -= 10
    # 估值合理性 10
    peg = g["peg"]
    if peg is not None:
        items["估值合理性"] = 10 if peg <= score_cfg.get("peg_full", 1.0) else 6
    bonus = 0
    if g["cont_div_years"] >= 5:
        bonus += score_cfg.get("bonus_cont_div", 3)
    if (g["ded_cagr"] is not None and g["np_cagr_3y"] is not None
            and g["ded_cagr"] > g["np_cagr_3y"]):
        bonus += score_cfg.get("bonus_deduct_cagr", 2)  # 扣非CAGR>净利CAGR（增长质量高）
    deductions = 0  # 门槛已排除负增长/低股息，扣分结构保留作兜底，封顶-20
    total = round(sum(items.values()) + bonus - deductions, 1)
    return {"score": total, "denominator": denominator, "detail": items, "bonus": bonus}


# ---------- 主入口：构建成长池 ----------

def build_growth_pool(spot: pd.DataFrame, params: dict, now, cache) -> dict:
    """成长池：海选 → 逐股指标 → 硬门槛 → 打分排名。返回 {passed, near_miss, stats}。"""
    gcfg = params.get("growth", {})
    if not gcfg.get("enabled", False):
        return {"passed": [], "near_miss": [], "candidates": 0}
    cand = growth_candidates(spot, params)
    log.info("成长池海选 %d 只", len(cand))
    passed, near_miss = [], []
    for _, r in cand.iterrows():
        symbol = str(r["symbol"]).zfill(6)
        try:
            fin_df = _load_cache("financial", symbol)
            div_df = _load_cache("dividend", symbol)
        except Exception as e:
            log.warning("成长池[%s] 缓存读取失败: %s", symbol, e)
            continue
        g = growth_metrics(r, fin_df, div_df, gcfg)
        ok, fails = growth_gate_pass(g, gcfg)
        sc = growth_score(g, gcfg)
        row = {
            "symbol": symbol, "name": str(r["name"]),
            "industry": str(r.get("industry") or ""),
            "close": _f(r.get("close")), "pe": _f(r.get("pe")), "pb": _f(r.get("pb")),
            **g, **sc, "fails": fails, "gate_pass": ok,
        }
        if ok:
            passed.append(row)
        else:
            row["fail_cnt"] = len([f for f in fails if "放行" not in f])
            near_miss.append(row)
    passed.sort(key=lambda x: x["score"], reverse=True)
    for i, row in enumerate(passed, 1):
        row["growth_rank"] = i
    near_miss.sort(key=lambda x: (-x["score"], x.get("fail_cnt", 9)))
    return {"passed": passed, "near_miss": near_miss[:10], "candidates": len(cand)}


def json_rows(p):
    import json
    return json.load(open(p)).get("rows", [])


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


def _f(v):
    try:
        import math
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
    except Exception:
        return None
