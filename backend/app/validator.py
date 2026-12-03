# -*- coding: utf-8 -*-
"""缓存数据统一校验层：完整性 + 准确度。

不同数据源（东财/新浪/同花顺/baostock）字段名与口径不一，缓存读写时统一校验：
- 完整性：必备列存在（按清洗层别名探测）、行数下限、日期新鲜度、日期无重复；
- 准确度：价格列可解析且为正、最高≥最低、收盘落在高低价区间内。

规则：
- 校验不通过的数据不写入缓存（避免脏数据长期污染）；
- 已缓存数据复核失败视为未命中，重新拉取；
- 空的分红/财务记录是合法数据（股票确实无分红/无披露），只校验非空记录的字段结构。
"""
import logging

import pandas as pd

from .fetcher import DIV_COLS, FIN_COLS
from .sanitize import _CN_UNIT

log = logging.getLogger(__name__)

FRESH_DAYS = 10        # 日期新鲜度：最新日期距今天数上限（覆盖春节等最长假期）
MIN_ROWS = {"kline": 5, "pb_hist": 250, "dividend": 1, "financial": 1}
DATE_COL = {"kline": "日期", "pb_hist": "trade_date"}

# 增量合并时重叠日期的收盘价允许偏差（前复权口径漂移，如新分红导致全历史重算）
OVERLAP_TOLERANCE = 0.05


def _aliases(kind: str) -> dict:
    """各类型必备列的别名组（与清洗层同口径）。"""
    if kind == "dividend":
        return {"报告期": DIV_COLS["report"], "每股股利": DIV_COLS["per_share"]}
    if kind == "financial":
        return {"ROE": FIN_COLS["roe"], "报告期": ["报告期"]}
    return {}


def _has_col(df: pd.DataFrame, aliases: list) -> bool:
    """列名探测：别名精确匹配优先，子串匹配兜底（兼容「资产负债率(%)」等带后缀列）。"""
    for a in aliases:
        if a in df.columns:
            return True
    return any(a in str(c) for c in df.columns for a in aliases)


def validate_df(kind: str, df: pd.DataFrame):
    """校验 (kind, df) → (ok: bool, issues: list[str])。df 为空仅 dividend/financial 合法。"""
    if df is None:
        return False, ["None"]
    if df.empty:
        if kind in ("dividend", "financial"):
            return True, []          # 空记录合法（无分红/无披露），由上层降级
        return False, ["空数据"]

    issues = []
    min_rows = MIN_ROWS.get(kind, 1)
    if len(df) < min_rows:
        issues.append(f"行数 {len(df)} < {min_rows}")

    # 完整性：必备列（别名探测）
    for name, aliases in _aliases(kind).items():
        if aliases and not _has_col(df, aliases):
            issues.append(f"缺{name}列")

    # 日期列：新鲜度 + 无重复
    date_col = DATE_COL.get(kind)
    if date_col and date_col in df.columns:
        dates = pd.to_datetime(df[date_col], errors="coerce").dropna()
        if dates.empty:
            issues.append(f"{date_col}列全部不可解析")
        else:
            stale = dates.max() < pd.Timestamp.now() - pd.Timedelta(days=FRESH_DAYS)
            if stale and kind in ("kline", "pb_hist"):
                issues.append(f"最新日期 {dates.max():%Y-%m-%d} 超过 {FRESH_DAYS} 天")
        if dates.duplicated().any():
            issues.append("日期存在重复")

    # 数据陈旧门禁：财务/现金流的最新报告期超过 3 年 → 数据陈旧或行序异常，拒绝落盘
    # （现金流行序缺陷 2026-12-03 复盘：曾以倒序缓存取到 2003 年的行）
    if kind in ("financial", "cashflow"):
        dcol = "报告期" if kind == "financial" else "REPORT_DATE"
        if dcol in df.columns:
            latest = pd.to_datetime(df[dcol], errors="coerce").dropna().max()
            if pd.notna(latest) and latest < pd.Timestamp.now() - pd.Timedelta(days=3 * 365):
                issues.append(f"最新报告期 {latest:%Y-%m-%d} 超过 3 年")

    # 脏值门禁：布尔占位/百分号字符串/中文单位数字一律拒绝落盘
    # （正常链路已在 sanitize_df 清洗掉；走到这里还有 = 绕过了写入门禁，宁拒不写）
    n_bool = n_pct = 0
    for col in df.columns:
        s = str(col)
        if any(k in s for k in ("日期", "报告期", "trade_date", "DATE", "date", "除权除息日")):
            continue  # 日期类列是文本语义，不查
        for v in df[col]:
            if isinstance(v, bool):
                n_bool += 1
            elif isinstance(v, str):
                t = v.strip()
                if t.endswith("%") or _CN_UNIT.match(t):
                    n_pct += 1
    if n_bool or n_pct:
        issues.append(f"脏值未清洗: 布尔占位 {n_bool} 条, 百分号/中文单位 {n_pct} 条"
                      "（应先过 sanitize_df）")

    # 准确度：价格类列
    if kind == "kline":
        if {"最高", "收盘"}.issubset(df.columns):
            high = pd.to_numeric(df["最高"], errors="coerce")
            close = pd.to_numeric(df["收盘"], errors="coerce")
            if (high.dropna() <= 0).any() or (close.dropna() <= 0).any():
                issues.append("存在非正价格")
            if "最低" in df.columns:
                low = pd.to_numeric(df["最低"], errors="coerce")
                if ((high < low) & high.notna() & low.notna()).any():
                    issues.append("存在最高<最低")
                bad = (close > high * 1.001) | (close < low * 0.999)
                if (bad & close.notna() & high.notna()).any():
                    issues.append("收盘越过高/低价区间")
        else:
            issues.append("缺最高/收盘列")

    if kind == "pb_hist" and "pb" in df.columns:
        pb = pd.to_numeric(df["pb"], errors="coerce")
        if (pb.dropna() < 0).any():
            issues.append("存在负 PB")

    return not issues, issues


def check_overlap(cached: pd.DataFrame, new: pd.DataFrame, date_col: str,
                  kind: str, symbol: str) -> None:
    """增量合并前的跨源一致性复核：重叠日期收盘价偏差超阈值只告警不拒绝
    （前复权在新分红后会整体重算，偏差可能合法，但要留痕）。"""
    if (date_col not in cached.columns or date_col not in new.columns
            or "收盘" not in cached.columns or "收盘" not in new.columns):
        return
    overlap = set(cached[date_col]) & set(new[date_col])
    if not overlap:
        return
    c1 = pd.to_numeric(cached[cached[date_col].isin(overlap)].set_index(date_col)["收盘"],
                       errors="coerce")
    c2 = pd.to_numeric(new[new[date_col].isin(overlap)].set_index(date_col)["收盘"],
                       errors="coerce")
    both = pd.concat([c1, c2], axis=1, keys=["old", "new"]).dropna()
    if both.empty:
        return
    drift = (both["new"] - both["old"]).abs() / both["old"]
    n_drift = (drift > OVERLAP_TOLERANCE).sum()
    if n_drift:
        log.warning("跨源一致性[%s/%s]: %d/%d 个重叠日期收盘偏差 >%.0f%%"
                    "（多为前复权重算，已保留新源）",
                    kind, symbol, n_drift, len(both), OVERLAP_TOLERANCE * 100)
