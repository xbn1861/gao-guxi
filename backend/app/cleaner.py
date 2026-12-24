# -*- coding: utf-8 -*-
"""数据清洗与派生指标计算（加固版）。

原则：缺失与异常不报错，只降级——
- 分红记录 NaN/零值剔除后再聚合；最近一年无分红 → 股息率归零并标记剔除；
- 分红同比需要上年基数，无基数返回 None 而不是除零；
- PB 分位用近 5 年历史分布计算，数据不足返回 None。
"""
from typing import Optional, Tuple

import pandas as pd

from .fetcher import DIV_COLS, FIN_COLS


def _pick_col(df: pd.DataFrame, aliases: list) -> Optional[str]:
    """按别名列表探测列名。"""
    for a in aliases:
        for c in df.columns:
            if a in str(c):
                return c
    return None


def price_position(hist: pd.DataFrame) -> Optional[float]:
    """位置% = (现价 − 近52周最低) ÷ (近52周最高 − 52周最低) × 100。"""
    if hist is None or hist.empty:
        return None
    try:
        high = float(hist["最高"].max())
        low = float(hist["最低"].min())
        close = float(hist["收盘"].iloc[-1])
        if high == low:
            return None
        return round((close - low) / (high - low) * 100, 2)
    except Exception:
        return None


def pb_percentile(pb_hist: pd.DataFrame, current_pb: Optional[float],
                  window_years: int = 5) -> Optional[float]:
    """当前 PB 在近 N 年历史中的百分位（0~1，越低越便宜）。

    pb_hist 需含 trade_date/pb 列（fetch_pb_history 返回）。
    """
    if pb_hist is None or pb_hist.empty or current_pb is None:
        return None
    try:
        df = pb_hist.copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=window_years)
        recent = df[(df["trade_date"] >= cutoff)
                    & pd.to_numeric(df["pb"], errors="coerce").notna()]
        if len(recent) < 120:  # 历史不足半年，分位无意义
            return None
        pb_series = pd.to_numeric(recent["pb"], errors="coerce").dropna()
        return round(float((pb_series < current_pb).sum()) / len(pb_series), 4)
    except Exception:
        return None


def _fy_of(report) -> Optional[int]:
    try:
        s = str(report)
        # 毫秒时间戳（旧缓存 to_json 残留）→ 年份，避免取前4位成 9782 年
        if s.isdigit() and len(s) >= 12:
            return int(pd.to_datetime(int(s), unit="ms").year)
        return int(s[:4])
    except Exception:
        return None


def _normalize_div(df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """分红表标准化：列别名探测、数值化、剔除 NaN/零值与未实施记录。"""
    report_col = _pick_col(df, DIV_COLS["report"])
    per_col = _pick_col(df, DIV_COLS["per_share"])
    if report_col is None or per_col is None:
        return None
    out = df[[report_col, per_col]].copy()
    out.columns = ["report", "per_share"]
    out["per_share"] = pd.to_numeric(out["per_share"], errors="coerce")
    out = out.dropna(subset=["per_share"])
    out = out[out["per_share"] > 0]           # NaN 与零值剔除
    if "进度" in df.columns:                   # 只统计已实施分红，避免预案重复计入
        implemented = df["进度"].astype(str).str.contains("实施")
        # 掩码按 out 的行索引对齐（out 已被 dropna 过滤，直接用 df 掩码会长度不匹配）
        out = out[implemented.reindex(out.index).fillna(False)]
    out["fy"] = out["report"].map(_fy_of)
    return out.dropna(subset=["fy"])


def div_per_share_stats(div_df: Optional[pd.DataFrame], now: pd.Timestamp,
                        years: int = 3) -> dict:
    """近 N 个完整财年每股分红的 中位数/最低值/最新值（元/股）。

    供「可持续股息率」计算：主口径 median（近3年现金分红中位数），
    保守口径 min（近3年最低）。注意：不区分特别分红（数据不可得），
    特别分红年份会抬高 median——口径局限见 docs。
    """
    out = {"median": None, "min": None, "latest": None, "years_used": 0}
    if div_df is None or div_df.empty:
        return out
    try:
        norm = _normalize_div(div_df)
        if norm is None or norm.empty:
            return out
        per_fy = norm.groupby("fy")["per_share"].sum()
        fy0 = latest_complete_fy(per_fy, now)
        if fy0 is None:
            return out
        yrs = [y for y in sorted(per_fy.index) if y and y <= fy0][-years:]
        vals = [float(per_fy[y]) for y in yrs
                if pd.notna(per_fy[y]) and per_fy[y] > 0]
        if not vals:
            return out
        out.update({"median": round(float(pd.Series(vals).median()), 4),
                    "min": round(float(min(vals)), 4),
                    "latest": round(float(vals[-1]), 4),
                    "years_used": len(vals)})
        return out
    except Exception:
        return out


def latest_complete_fy(per_fy: pd.Series, now: pd.Timestamp) -> Optional[int]:
    """最近完整财年：当前日期在 N 年 4 月 30 日（年报披露截止）之前时为 N-1。"""
    if per_fy.empty:
        return None
    cutoff = now.replace(month=4, day=30)
    limit = now.year if now > cutoff else now.year - 1
    return min(int(per_fy.index.max()), limit)


def div_growth_stats(div_df, now: pd.Timestamp, years: int = 3) -> dict:
    """近 N 年每股股利成长：CAGR + 稳定性（std/|mean|）。

    数据不足（< years+1 个财年且首年>0）→ basis="single_year_fallback"，
    cagr=None（缺失降级单年，不当 0 分）。
    """
    out = {"cagr": None, "stability": None, "basis": "single_year_fallback"}
    if div_df is None or div_df.empty:
        return out
    try:
        norm = _normalize_div(div_df)
        if norm is None or norm.empty:
            return out
        per_fy = norm.groupby("fy")["per_share"].sum()
        fy0 = latest_complete_fy(per_fy, now)
        if fy0 is None:
            return out
        yrs = [y for y in sorted(per_fy.index) if y and y <= fy0][-(years + 1):]
        vals = [float(per_fy[y]) for y in yrs if pd.notna(per_fy[y]) and per_fy[y] > 0]
        if len(vals) < years + 1 or vals[0] <= 0:
            return out
        cagr = (vals[-1] / vals[0]) ** (1 / years) - 1
        s = pd.Series(vals)
        out.update({"cagr": round(cagr * 100, 2),
                    "stability": round(float(s.std() / abs(s.mean())), 4)
                    if s.mean() else None,
                    "basis": f"div_cagr_{years}y"})
        return out
    except Exception:
        return out


def np_growth_stats(fin_df, years: int = 3) -> dict:
    """近 N 年净利润成长：扣非齐全用扣非（deduct_non_recurring），任一年扣非
    缺失整段回退净利润（net_profit_fallback，含非经常性损益），不足 years+1
    个年度值 → single_year_fallback。禁止混口径插补（不允许某年扣非某年净利润拼 CAGR）。

    口径纪律（2026-12-03 裁决）：financial 缓存含扣非净利润列（阶段0曾误判
    "扣非不可得"，实为可得），但扣非缺失股票整段回退并标记，绝无假口径。
    """
    out = {"cagr": None, "volatility": None, "basis": "single_year_fallback",
           "note": None}
    if fin_df is None or fin_df.empty:
        return out
    try:
        report_col = _pick_col(fin_df, ["报告期"])
        np_col = _pick_col(fin_df, ["净利润"])
        ded_col = _pick_col(fin_df, ["扣非净利润"])
        if report_col is None or np_col is None:
            return out
        df = fin_df.copy()
        df["年"] = df[report_col].astype(str).str[:4]
        ann = df[df[report_col].astype(str).str.contains("12-31", na=False)]
        if ann.empty:
            return out
        ann = ann.drop_duplicates(subset="年", keep="first").sort_values("年")

        def _cagr(col):
            vs = ann[ann[col].notna()]
            pairs = [(int(y), float(v)) for y, v in zip(vs["年"], vs[col])]
            if len(pairs) < years + 1:
                return None, None
            tail = pairs[-(years + 1):]
            span = tail[-1][0] - tail[0][0]
            vals = [v for _, v in tail]
            if span != years or vals[0] <= 0 or vals[-1] <= 0:
                return None, None
            cagr = ((vals[-1] / vals[0]) ** (1 / years) - 1) * 100
            s = pd.Series(vals)
            vol = float(s.std() / abs(s.mean())) if s.mean() else None
            return round(cagr, 2), round(vol, 4) if vol is not None else None

        # 扣非齐全才用扣非；任一年缺失整段回退净利润（禁止混口径）
        if ded_col is not None:
            c, vol = _cagr(ded_col)
            if c is not None:
                out.update({"cagr": c, "volatility": vol,
                            "basis": "deduct_non_recurring"})
                return out
        c, vol = _cagr(np_col)
        if c is not None:
            out.update({"cagr": c, "volatility": vol,
                        "basis": "net_profit_fallback",
                        "note": "未用扣非，受非经常性损益影响"})
        return out
    except Exception:
        return out


def revenue_stability_stats(fin_df, cagr_years: int = 3,
                            decline_periods: int = 4) -> dict:
    """近N年营收CAGR + 近M个报告期营收同比下滑期数（营收稳定性硬门槛）。

    - CAGR：年报（报告期含12-31）营业总收入，近 cagr_years+1 个年度值，
      跨度须等于 cagr_years，任一年缺失整段不算（禁止混口径拼 CAGR）；
    - 下滑期数：最近 decline_periods 个报告期（含季报）营业总收入同比增长率
      <0 的期数；非空值不足 3 期 → None（窗口不完整不下结论）。
    两者均不可得时均为 None：上层标 revenue_unknown 放行，不当0、不误杀。
    """
    out: dict = {"cagr": None, "decline_count": None, "max_decline": None}
    if fin_df is None or fin_df.empty:
        return out
    try:
        report_col = _pick_col(fin_df, ["报告期"])
        rev_col = _pick_col(fin_df, ["营业总收入"])
        yoy_col = _pick_col(fin_df, ["营业总收入同比增长率"])
        if report_col is None or rev_col is None:
            return out
        df = fin_df.copy()
        df["_报告"] = df[report_col].astype(str)
        ann = df[df["_报告"].str.contains("12-31", na=False)].copy()
        ann["_年"] = ann["_报告"].str[:4]
        ann = ann.drop_duplicates(subset="_年", keep="first").sort_values("_年")
        pairs = [(int(y), float(v)) for y, v in
                 zip(ann["_年"], pd.to_numeric(ann[rev_col], errors="coerce"))
                 if pd.notna(v)]
        if len(pairs) >= cagr_years + 1:
            tail = pairs[-(cagr_years + 1):]
            span = tail[-1][0] - tail[0][0]
            if span == cagr_years and tail[0][1] > 0 and tail[-1][1] > 0:
                cagr = ((tail[-1][1] / tail[0][1]) ** (1 / cagr_years) - 1) * 100
                out["cagr"] = round(cagr, 2)
        if yoy_col is not None:
            srt = df.sort_values("_报告")
            yoy = pd.to_numeric(srt[yoy_col], errors="coerce").dropna()
            tail = yoy[-decline_periods:]
            if len(tail) >= 3:
                out["decline_count"] = int((tail < 0).sum())
                negs = [-v for v in tail if v < 0]
                out["max_decline"] = round(max(negs), 2) if negs else 0.0
        return out
    except Exception:
        return out


def cash_quality_3y(cash_df, years: int = 3) -> Optional[float]:
    """近 N 年净现比中位数（逐年 OCF/净利润 比值的中位数，median 参数化口径）。

    数据不足 → None（保留单年值展示，不当 0 分）。
    """
    if cash_df is None or cash_df.empty:
        return None
    try:
        df = cash_df.copy()
        if "REPORT_DATE" in df.columns:
            df = df.sort_values("REPORT_DATE")
        df = df.tail(years)
        ocf = pd.to_numeric(df.get("NETCASH_OPERATE"), errors="coerce")
        npv = pd.to_numeric(df.get("NETPROFIT"), errors="coerce")
        ratios = (ocf / npv)[(npv > 0) & ocf.notna()].dropna()
        if ratios.empty:
            return None
        return round(float(ratios.median()), 2)
    except Exception:
        return None


def dividend_metrics(div_df: Optional[pd.DataFrame], price: float,
                     now: pd.Timestamp, window_years: int = 5) -> dict:
    """东财口径股息率 + 分红同比 + 分红连续性（防价值陷阱）。

    返回 dict(dividend_yield, div_yoy, div_gap_count, no_recent_dividend)：
    - 最近完整财年无实施分红 → 股息率归零、no_recent_dividend=True（上层剔除）；
    - div_gap_count：统计区间内（上市首年至最近完整财年，最多回看 window_years 年）
      每股分红为零/缺失的年份数（断档）。
    """
    result = {"dividend_yield": None, "div_yoy": None,
              "div_gap_count": None, "no_recent_dividend": False,
              "dps": None, "fy0": None,
              "cont_years": None, "first_fy": None}
    if div_df is None or div_df.empty or not price:
        result["no_recent_dividend"] = True   # 无任何分红记录 → 视同近年无分红
        return result
    try:
        norm = _normalize_div(div_df)
        if norm is None or norm.empty:
            result["no_recent_dividend"] = True
            return result
        per_fy = norm.groupby("fy")["per_share"].sum()
        fy0 = latest_complete_fy(per_fy, now)
        if fy0 is None:
            result["no_recent_dividend"] = True
            return result

        cur = float(per_fy.get(fy0, 0.0))
        result["fy0"] = fy0
        if cur <= 0:
            # 最近完整财年没分红：股息率直接归零并剔除，而不是报错
            result["dividend_yield"] = 0.0
            result["no_recent_dividend"] = True
            result["div_gap_count"] = _count_gaps(per_fy, fy0, window_years)
            result["cont_years"], result["first_fy"] = _count_consecutive(per_fy, fy0)
            return result

        prev = per_fy.get(fy0 - 1)
        yoy = round((cur - float(prev)) / float(prev) * 100, 2) if prev and prev > 0 else None
        result.update({"dividend_yield": round(cur / price * 100, 2),
                       "div_yoy": yoy, "dps": cur,
                       "div_gap_count": _count_gaps(per_fy, fy0, window_years),
                       "cont_years": _count_consecutive(per_fy, fy0)[0],
                       "first_fy": int(per_fy.index.min())})
        return result
    except Exception:
        result["no_recent_dividend"] = True
        return result


def _count_consecutive(per_fy: pd.Series, fy0: int) -> tuple:
    """连续分红年数：从 fy0 往前连续每年有分红的年数，遇断档停止计数。

    返回 (cont_years, first_fy)：first_fy 为缓存中最早财年，供上层判断
    历史是否足以评估「连续≥N年」（数据窗口不够时不算数）。
    """
    cont = 0
    fy = fy0
    while True:
        v = per_fy.get(fy, 0.0)
        if pd.isna(v) or v <= 0:
            break
        cont += 1
        fy -= 1
    return cont, int(per_fy.index.min())


def _count_gaps(per_fy: pd.Series, fy0: int, window_years: int) -> int:
    """区间内断档年数：从 max(首年, fy0-window+1) 到 fy0，分红为零/缺失的年份。"""
    start = max(int(per_fy.index.min()), fy0 - window_years + 1)
    gaps = 0
    for fy in range(start, fy0 + 1):
        v = per_fy.get(fy, 0.0)
        if pd.isna(v) or v <= 0:
            gaps += 1
    return gaps


def _pct_num(s: pd.Series) -> pd.Series:
    """百分号/布尔脏值清洗：'6.16%'→6.16，False/空→NaN，普通数字原样。"""
    return pd.to_numeric(
        s.astype(str).str.rstrip("%").str.strip()
         .replace({"": None, "False": None, "True": None, "nan": None, "None": None, "--": None}),
        errors="coerce",
    )


def roe_3y_avg(fin_df: Optional[pd.DataFrame], now: pd.Timestamp) -> Optional[float]:
    """ROE 近3个完整财年平均（%），列名按别名探测。"""
    if fin_df is None or fin_df.empty:
        return None
    try:
        roe_col = _pick_col(fin_df, FIN_COLS["roe"])
        report_col = _pick_col(fin_df, ["报告期"])
        if roe_col is None or report_col is None:
            return None
        df = fin_df.copy()
        df["fy"] = df[report_col].map(_fy_of)
        df[roe_col] = _pct_num(df[roe_col])
        per_fy = df.groupby("fy")[roe_col].last()
        limit = now.year - 1
        years = [y for y in per_fy.index if y and y <= limit][-3:]
        vals = [float(per_fy[y]) for y in years if pd.notna(per_fy[y])]
        return round(sum(vals) / len(vals), 2) if vals else None
    except Exception:
        return None


def eps_for_fy(fin_df: Optional[pd.DataFrame], fy: Optional[int]) -> Optional[float]:
    """指定财年 EPS（每股收益，元）：优先该财年，其次其前最近可得年份。

    baostock 源列名为「每股收益」（epsTTM 年报口径），东财源若有同名列同样适用。
    """
    if fin_df is None or fin_df.empty or fy is None:
        return None
    try:
        eps_col = _pick_col(fin_df, ["每股收益"])
        report_col = _pick_col(fin_df, ["报告期"])
        if eps_col is None or report_col is None:
            return None
        df = fin_df.copy()
        df["fy"] = df[report_col].map(_fy_of)
        df[eps_col] = _pct_num(df[eps_col])
        per_fy = df.groupby("fy")[eps_col].last()
        for y in sorted([y for y in per_fy.index if y and y <= fy], reverse=True):
            v = per_fy.get(y)
            if v is not None and not pd.isna(v) and v > 0:
                return float(v)
        return None
    except Exception:
        return None


def financial_ratios(fin_df: Optional[pd.DataFrame]) -> dict:
    """资产负债率与净利润同比（最近报告期，列名按别名探测）。"""
    out = {"debt_ratio": None, "np_yoy": None}
    if fin_df is None or fin_df.empty:
        return out
    try:
        row = fin_df.iloc[-1]
        debt_col = _pick_col(fin_df, FIN_COLS["debt"])
        yoy_col = _pick_col(fin_df, FIN_COLS["np_yoy"])
        if debt_col is not None:
            # 资产负债率部分报告期缺失（如新浪利润表不带），从最近行向前找首个非空值
            ser = _pct_num(fin_df[debt_col]).dropna()
            if len(ser):
                out["debt_ratio"] = float(ser.iloc[-1])
        if yoy_col is not None:
            out["np_yoy"] = _pct_num(pd.Series(fin_df[yoy_col])).iloc[-1]
            if pd.isna(out["np_yoy"]):
                out["np_yoy"] = None
        return out
    except Exception:
        return out


def coverage_metrics_3y(cash_df: Optional[pd.DataFrame]) -> tuple:
    """近3个报告期的 OCF/FCF/分红支出 中位数（元），供价值白马覆盖约束。

    - OCF 中位数：经营活动现金流净额（近3行中位）；
    - FCF 中位数：经营现金流净额 − 资本开支（均有值的行）；
    - 分红支出中位数：DIV_PAY > 0 的行；该列缺失或空值时回退东财口径
      ASSIGN_DIVIDEND_PORFIT（含利息、偏保守，与 cashflow_metrics 同口径）——
      东财现金流缓存无 DIV_PAY 列，缺此回退会让覆盖倍数恒 None（12-24 修）。
    缺失返回 None（数据不足交打分层，宁缺勿错杀）。
    """
    if cash_df is None or cash_df.empty:
        return None, None, None
    try:
        df = cash_df.copy()
        if "REPORT_DATE" in df.columns:
            df = df.sort_values("REPORT_DATE")
            # 口径必须取年报（12-31），不能取最近3个报告期——东财现金流是季度累计值，
            # 取 Q1/Q2/Q3 会把单季度分红与半年累计 OCF 相比，覆盖倍数完全失真（12-24 修）
            annual = df[df["REPORT_DATE"].astype(str).str.contains("-12-31")]
            df = annual.tail(3) if not annual.empty else df.tail(3)
        else:
            df = df.tail(3)
        nan_col = pd.Series([float("nan")] * len(df), index=df.index)

        def _col(name: str):
            """列存在则取数值序列，缺失整列退回全 NaN（避免 to_numeric(None) 返回标量）。"""
            return pd.to_numeric(df[name], errors="coerce") if name in df.columns else nan_col

        ocf = _col("NETCASH_OPERATE").dropna()
        capex = _col("CONSTRUCT_LONG_ASSET")
        div = _col("DIV_PAY")
        if "ASSIGN_DIVIDEND_PORFIT" in df.columns:
            div = div.fillna(_col("ASSIGN_DIVIDEND_PORFIT"))
        div = div[div > 0].dropna()
        ocf_med = round(float(ocf.median()), 2) if len(ocf) else None
        div_med = round(float(div.median()), 2) if len(div) else None
        if ocf_med is None:
            return None, None, div_med
        # FCF = OCF − capex（均有值的行）
        both = pd.DataFrame({"ocf": pd.to_numeric(df.get("NETCASH_OPERATE"), errors="coerce"),
                             "capex": capex}).dropna()
        fcf_med = round(float((both["ocf"] - both["capex"]).median()), 2) if len(both) else None
        return ocf_med, fcf_med, div_med
    except Exception:
        return None, None, None


def ocf_div_cover_3y(cash_df, div_df, years: int = 3) -> dict:
    """近N年 经营现金流净额中位数 与 现金分红总额中位数（盈利质量校验）。

    - OCF：年报（REPORT_DATE 含 12-31）NETCASH_OPERATE 非空的最近 years 年，
      不足 years 年 → None（中位数防单年波动）；
    - 分红总额：每股股利 × 总股本（分红缓存聚合），只统计已实施记录，
      按财年聚合后取最近 years 年中位数，不足 → None。
    任一缺失上层标 ocf_cover_basis=na 放行（缺失≠0、不误杀）。
    """
    out: dict = {"ocf_med": None, "div_med": None}
    if div_df is not None and not div_df.empty:
        try:
            df = div_df.copy()
            dps_col = _pick_col(df, ["每股股利"])
            sh_col = _pick_col(df, ["总股本"])
            report_col = _pick_col(df, DIV_COLS["report"])
            if dps_col and sh_col and report_col:
                df["_dps"] = pd.to_numeric(df[dps_col], errors="coerce")
                df["_sh"] = pd.to_numeric(df[sh_col], errors="coerce")
                ok = df["_dps"].notna() & (df["_dps"] > 0) & df["_sh"].notna()
                if "进度" in df.columns:
                    ok &= df["进度"].astype(str).str.contains("实施")
                df = df[ok]
                df["_fy"] = df[report_col].astype(str).str[:4]
                per_fy = (df["_dps"] * df["_sh"]).groupby(df["_fy"]).sum()
                totals = [float(v) for v in per_fy.values if v > 0][-years:]
                if len(totals) >= years:
                    out["div_med"] = round(float(pd.Series(totals).median()), 2)
        except Exception:
            pass
    if cash_df is not None and not cash_df.empty:
        try:
            cdf = cash_df.copy()
            if "REPORT_DATE" in cdf.columns:
                cdf = cdf.sort_values("REPORT_DATE")
            rd = cdf.get("REPORT_DATE")
            if rd is not None:
                annual = cdf[rd.astype(str).str.contains("12-31", na=False)]
            else:
                annual = cdf
            ocf = pd.to_numeric(annual.get("NETCASH_OPERATE"), errors="coerce").dropna()
            ocfs = [float(v) for v in ocf][-years:]
            if len(ocfs) >= years:
                out["ocf_med"] = round(float(pd.Series(ocfs).median()), 2)
        except Exception:
            pass
    return out


def cashflow_metrics(cash_df: Optional[pd.DataFrame]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """净现比、FCF 覆盖倍数与分红率（最新可得报告期口径）。

    净现比   = 经营活动现金流净额 ÷ 净利润（>80% 达标，防借钱分红）
    FCF覆盖 = (经营现金流净额 − 资本开支) ÷ 分红支出
    分红率   = 分红支出 ÷ 净利润 × 100（「分配股利、利润或偿付利息支付的现金」
              含利息，作为分红总额的近似；精确口径需个股分红总额×股本）
    - 行序不假设：部分源（baostock）返回最新在前的倒序，统一按报告期排序后
      从最新向前找首个可算的行（2026-12-03 复盘修复，曾取到 2003 年陈旧行）。
    - 数据缺失返回 (None, None, None)：净现比加分记 0（不给满分）、不打现金流恶化标。
    """
    if cash_df is None or cash_df.empty:
        return None, None, None
    try:
        df = cash_df.copy()
        if "REPORT_DATE" in df.columns:
            df = df.sort_values("REPORT_DATE")
        ocf_to_np = fcf_cover = payout_ratio = None
        # 从最新报告期向前找首个可算的行（最新报告期字段缺失时不降级到陈旧行）
        for _, row in reversed(list(df.iterrows())):
            ocf = pd.to_numeric(row.get("NETCASH_OPERATE"), errors="coerce")
            np_ = pd.to_numeric(row.get("NETPROFIT"), errors="coerce")
            capex = pd.to_numeric(row.get("CONSTRUCT_LONG_ASSET"), errors="coerce")
            div_paid = pd.to_numeric(row.get("DIV_PAY"), errors="coerce")
            if pd.isna(div_paid):
                # 东财主源口径：该科目字段名为 ASSIGN_DIVIDEND_PORFIT（含利息，
                # 覆盖倍数偏保守；阶段6拍板 b，缺失≠0分映射兜底）
                div_paid = pd.to_numeric(row.get("ASSIGN_DIVIDEND_PORFIT"), errors="coerce")

            if ocf_to_np is None:
                if pd.notna(ocf) and pd.notna(np_) and np_ > 0:
                    ocf_to_np = round(float(ocf) / float(np_), 2)
                if ocf_to_np is None:
                    # baostock 备用源口径：只提供比率 CFOToNP（经营现金流净额÷净利润），
                    # 原始金额不可得，FCF 覆盖倍数保持 None（保守降级）
                    cfo = pd.to_numeric(row.get("CFOToNP"), errors="coerce")
                    if pd.notna(cfo):
                        ocf_to_np = round(float(cfo), 2)
            # 分红率 / FCF 覆盖只用年报（12-31）：季度累计行的分红支出是全年已派现金、
            # 净利润与经营现金流只到当季，比出来虚高或虚低（三季报口径实测分红率
            # 156%/136%/109%，12-24 修）；无年报行则留 None，宁缺不给假数
            _is_annual = "-12-31" in str(row.get("REPORT_DATE", ""))
            if fcf_cover is None and _is_annual and pd.notna(ocf) and pd.notna(capex) \
                    and pd.notna(div_paid) and div_paid > 0:
                fcf_cover = round((float(ocf) - float(capex)) / float(div_paid), 2)
            if payout_ratio is None and _is_annual and pd.notna(np_) and np_ > 0 \
                    and pd.notna(div_paid) and div_paid > 0:
                payout_ratio = round(float(div_paid) / float(np_) * 100, 2)
            if ocf_to_np is not None and fcf_cover is not None and payout_ratio is not None:
                break
        return ocf_to_np, fcf_cover, payout_ratio
    except Exception:
        return None, None, None
