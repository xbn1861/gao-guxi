# -*- coding: utf-8 -*-
"""baostock 预留备用数据源（免费、无需注册）。

baostock 走自建数据服务器，无公开网页接口的反爬限流；数据每日
17:30-19:00 更新，与本项目收盘后跑批时点匹配。仅覆盖日K、分红除权
除息与季频财务，不含实时行情快照。接口变更只改这一个文件。

口径对齐（清洗层无需感知数据源差异）：
- 财务输出列名对齐东财别名（FIN_COLS）：报告期/加权净资产收益率/
  资产负债率/净利润增长率；
- 现金流量表 baostock 只提供比率（CFOToNP = 经营现金流净额÷净利润），
  不提供原始金额，FCF 覆盖倍数在该源降级为 None（cleaner 兼容）；
- 分红表输出「除权除息日 + 每股股利(税前)」，对齐 DIV_COLS 别名；
  无除权除息日的预案记录直接剔除，避免重复计入。

取数窗口年份读 strategy_params.json 的 fetcher 配置，不硬编码。
"""
import atexit
import logging
import threading
from datetime import datetime
from typing import Optional

import pandas as pd

log = logging.getLogger(__name__)

_bs = None
_bs_lock = threading.Lock()
_FAIL = object()   # 登录失败标记，避免每只股票重复重试登录


def to_bs_code(symbol: str) -> str:
    """'601398' → 'sh.601398'；0/3开头→sz.，4/8→bj.，其余→sh.。"""
    s = str(symbol).zfill(6)
    if s[0] in "03":
        return f"sz.{s}"
    if s[0] in "48":
        return f"bj.{s}"
    return f"sh.{s}"


def industry_map() -> dict:
    """全市场行业映射 {'601398': '银行'}，一次调用拿全量；失败返回 {}。

    行业黑名单过滤与 is_bank 判断依赖该映射（东财/腾讯全市场快照
    均不含行业列）；失败时由 fetch_spot 优雅降级为空行业。
    """
    bs = _api()
    if bs is None:
        return {}
    try:
        df = _get_data(bs.query_stock_industry())
    except Exception as e:
        log.debug("baostock industry_map 失败: %s", e)
        return {}
    if df is None or df.empty:
        return {}
    return {str(c).split(".")[-1]: str(i)
            for c, i in zip(df["code"], df["industry"]) if c}


def _api():
    """惰性登录；未安装 baostock 或登录失败返回 None（主流程静默回落）。"""
    global _bs, _FAIL
    if _bs is _FAIL:
        return None
    if _bs is None:
        with _bs_lock:
            if _bs is None:
                try:
                    import baostock as bs
                    lg = bs.login()
                    if lg.error_code != "0":
                        raise RuntimeError(
                            f"baostock login failed: {lg.error_msg}")
                    _bs = bs
                    atexit.register(bs.logout)
                except Exception as e:
                    log.warning("baostock 不可用（备用源跳过）: %s", e)
                    _bs = _FAIL
                    return None
    return _bs


def _get_data(rs) -> pd.DataFrame:
    """baostock ResultData → DataFrame。

    不用 rs.get_data()：其内部分页拼接依赖 df.append（pandas 2.0 已移除），
    会 AttributeError。改走官方游标 API 逐行取数，兼容新旧 pandas。
    """
    rows = []
    while (rs.error_code == "0") and rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=list(rs.fields))


def _year_window(key: str, default: int) -> int:
    """取数窗口年份：读 strategy_params.json 的 fetcher 配置。"""
    try:
        from .params import load_params
        return int(load_params().get("fetcher", {}).get(key, default))
    except Exception:
        return default


def _recent_years(n: int) -> list:
    y = datetime.now().year
    return list(range(y - n + 1, y + 1))


def _merge_financial(roe_map: dict, debt_map: dict, growth_map: dict,
                     eps_map: Optional[dict] = None) -> pd.DataFrame:
    """合并季频数据为东财口径：报告期/加权净资产收益率/资产负债率/净利润增长率/每股收益。"""
    years = sorted(set(roe_map) | set(debt_map) | set(growth_map))
    rows = [{"报告期": f"{y}-12-31",
             "加权净资产收益率": roe_map.get(y),
             "资产负债率": debt_map.get(y),
             "净利润增长率": growth_map.get(y),
             "每股收益": (eps_map or {}).get(y)} for y in years]
    return pd.DataFrame(rows)


def financial(symbol: str, year_window: Optional[int] = None) -> Optional[pd.DataFrame]:
    """季频财务（备用源）：ROE/资产负债率/净利润增速，列名对齐 FIN_COLS 别名。

    roe_3y_avg 需近 3 个完整财年 ROE → 逐年取年报（quarter=4）；
    资产负债率与净利润增速 cleaner 只读最近报告期 → 取最近两年即可。
    """
    bs = _api()
    if bs is None:
        return None
    n = year_window if year_window is not None else _year_window("bs_fin_year_window", 5)
    code = to_bs_code(symbol)
    roe_map, debt_map, growth_map, eps_map = {}, {}, {}, {}
    try:
        for y in _recent_years(n):
            df = _get_data(bs.query_profit_data(code=code, year=y, quarter=4))
            if df is not None and not df.empty:
                roe_map[y] = str(df.iloc[0].get("roeAvg", "")) or None
                # epsTTM 与 ROE 同一接口字段（年报口径≈当年 EPS），零额外请求
                eps_map[y] = str(df.iloc[0].get("epsTTM", "")) or None
        for y in _recent_years(2):
            df = _get_data(bs.query_balance_data(code=code, year=y, quarter=4))
            if df is not None and not df.empty:
                debt_map[y] = str(df.iloc[0].get("assetLiabilityRatio", "")) or None
            df = _get_data(bs.query_growth_data(code=code, year=y, quarter=4))
            if df is not None and not df.empty:
                growth_map[y] = str(df.iloc[0].get("YOYNI", "")) or None
    except Exception as e:
        log.debug("baostock financial %s 失败: %s", symbol, e)
        return pd.DataFrame()
    return _merge_financial(roe_map, debt_map, growth_map, eps_map)


def cashflow(symbol: str, year_window: Optional[int] = None) -> Optional[pd.DataFrame]:
    """季频现金流量（备用源）：仅比率口径（CFOToNP = 经营现金流净额÷净利润）。

    baostock 不提供原始金额（经营现金流净额/资本开支/分红支出），
    FCF 覆盖倍数在该源降级为 None，cleaner.cashflow_metrics 兼容此口径。
    """
    bs = _api()
    if bs is None:
        return None
    n = year_window if year_window is not None else _year_window("bs_cf_year_window", 3)
    frames = []
    try:
        for y in _recent_years(n):
            df = _get_data(bs.query_cash_flow_data(code=to_bs_code(symbol), year=y,
                                                   quarter=4))
            if df is not None and not df.empty:
                frames.append(df)
    except Exception as e:
        log.debug("baostock cashflow %s 失败: %s", symbol, e)
        return pd.DataFrame()
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    return out[["statDate", "CFOToNP"]].rename(columns={"statDate": "报告期"})


def dividend(symbol: str, year_window: Optional[int] = None) -> Optional[pd.DataFrame]:
    """分红除权除息（备用源）：输出「除权除息日 + 每股股利(税前)」。

    按除权除息日逐年查询；无除权除息日的预案记录剔除，
    避免未实施分红重复计入。
    """
    bs = _api()
    if bs is None:
        return None
    n = year_window if year_window is not None else _year_window("bs_div_year_window", 6)
    frames = []
    try:
        for y in _recent_years(n):
            df = _get_data(bs.query_dividend_data(code=to_bs_code(symbol), year=y,
                                                  yearType="operate"))
            if df is not None and not df.empty:
                frames.append(df)
    except Exception as e:
        log.debug("baostock dividend %s 失败: %s", symbol, e)
        return pd.DataFrame()
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out = out[out["dividOperateDate"].astype(str).str.len() > 0]
    return out[["dividOperateDate", "dividCashPsBeforeTax"]].rename(
        columns={"dividOperateDate": "除权除息日",
                 "dividCashPsBeforeTax": "每股股利(税前)"})


def _norm_date(d: str) -> str:
    """'20250601' → '2025-06-01'；已是 YYYY-MM-DD 则原样返回。

    baostock 接口只认 YYYY-MM-DD，调用方（snapshot 位置% 窗口）传 8 位格式。
    """
    d = str(d).strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return d


def history(symbol: str, start: str, end: str) -> Optional[pd.DataFrame]:
    """日K（前复权，备用源）：输出 日期/最高/最低/收盘，对齐 price_position。"""
    bs = _api()
    if bs is None:
        return None
    try:
        df = _get_data(bs.query_history_k_data_plus(
            to_bs_code(symbol), "date,high,low,close",
            start_date=_norm_date(start), end_date=_norm_date(end),
            frequency="d", adjustflag="2"))   # 1后复权 2前复权 3不复权
    except Exception as e:
        log.debug("baostock history %s 失败: %s", symbol, e)
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.rename(columns={"date": "日期", "high": "最高",
                             "low": "最低", "close": "收盘"})
    for c in ("最高", "最低", "收盘"):   # baostock 返回字符串，数值化
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out


def valuation_history(symbol: str, start: str, end: str) -> Optional[pd.DataFrame]:
    """估值历史（备用源）：输出 trade_date/pe/pb，对齐 cleaner.pb_percentile。

    baostock 日K自带估值字段（pbMRQ = 市净率MRQ，peTTM = 市盈率TTM），
    不复权口径（估值与复权无关），免费无需注册、无反爬限流。
    """
    bs = _api()
    if bs is None:
        return None
    try:
        df = _get_data(bs.query_history_k_data_plus(
            to_bs_code(symbol), "date,peTTM,pbMRQ",
            start_date=start, end_date=end, frequency="d",
            adjustflag="3"))
    except Exception as e:
        log.debug("baostock valuation_history %s 失败: %s", symbol, e)
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.rename(columns={"date": "trade_date", "peTTM": "pe", "pbMRQ": "pb"})
    for c in ("pe", "pb"):   # baostock 返回字符串，数值化
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out
