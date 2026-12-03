# -*- coding: utf-8 -*-
"""多数据源获取层。

- 每类数据定义源链（主源 → 备用源 → baostock/Tushare 预留），逐源尝试，
  全部失败返回 None 由上层降级，而不是抛错中断整表。
- 列名映射集中在这一层，接口随数据源改版变动时只改这里。
"""
import logging
import time
from typing import Callable, List, Optional, Tuple

import pandas as pd

log = logging.getLogger(__name__)

SPOT_COL_MAP = {
    "代码": "symbol", "名称": "name", "最新价": "close",
    "市盈率-动态": "pe", "市净率": "pb", "换手率": "turnover",
    "总市值": "total_mv",
}

# 分红与财务的列别名（不同源的口径名不同，清洗层按此检测）
DIV_COLS = {"report": ["报告期", "报告期/除权日", "除权除息日"],
            "per_share": ["每股股利(税前)", "每股股利", "派息比例"]}
FIN_COLS = {"roe": ["加权净资产收益率", "净资产收益率"],
            "debt": ["资产负债率"],
            "np_yoy": ["净利润增长率", "净利润同比增长率"],
            "eps": ["每股收益"]}


def _retry(fn: Callable, n: int = 3, wait: int = 2, **kw):
    for i in range(n):
        try:
            return fn(**kw)
        except Exception as e:
            if i == n - 1:
                raise
            time.sleep(wait * (i + 1))


def _try_sources(providers: List[Tuple[str, Callable]], symbol: str,
                 kind: str = "") -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """源链逐源尝试：返回 (df, 源名) 或 (None, None)。

    每个源的返回先过 validator 校验（列完整性），不合格继续下一源——
    防止返回结构不齐的源堵住后面的好源（12-03 实测：新浪「日期」列不叫
    「报告期」会被缓存层拒收，但非空 df 会堵住同花顺/baostock）。
    """
    from . import validator   # 延迟导入：validator 反向依赖本模块的列别名常量
    for name, fn in providers:
        try:
            df = fn(symbol)
            if df is not None and not df.empty:
                if kind:
                    ok, issues = validator.validate_df(kind, df)
                    if not ok:
                        log.warning("数据源[%s] %s 校验不合格(%s)，换下一源: %s",
                                    name, symbol, "; ".join(issues), symbol)
                        continue
                return df, name
        except Exception as e:
            log.warning("数据源[%s] %s 失败: %s", name, symbol, e)
    return None, None


# ---------- 全市场快照 ----------

SPOT_TX_MAP = {"code": "symbol", "name": "name", "zxj": "close",
               "pe_ttm": "pe", "pn": "pb", "hsl": "turnover", "zsz": "total_mv"}


def _spot_em() -> pd.DataFrame:
    """东财 push2 全市场快照，单次尝试。

    限流时原地重试只会延长封禁（push2 对 GitHub Actions 共享出口 IP
    尤其敏感），失败直接切源，由 fetch_spot 决定回落顺序。
    """
    import akshare as ak
    df = ak.stock_zh_a_spot_em()
    df = df.rename(columns=SPOT_COL_MAP)
    return df[[*SPOT_COL_MAP.values()]]


def _spot_tx() -> pd.DataFrame:
    """腾讯全市场快照（东财被限流时的备用源）。

    腾讯列名：zxj最新价 pe_ttm市盈率 pn市净率 hsl换手率 zsz总市值(亿)；
    缺失值以 '-' 返回，统一数值化成 NaN。
    """
    import akshare as ak
    df = ak.stock_zh_a_spot_tx()
    # 先取子集再重命名：腾讯源另有 turnover(成交量) 列，直接重命名会产生重名列
    df = df[[*SPOT_TX_MAP.keys()]].rename(columns=SPOT_TX_MAP)
    df["symbol"] = df["symbol"].astype(str).str[-6:]   # 'sh600519' → '600519'
    for col in ("close", "pe", "pb", "turnover", "total_mv"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["total_mv"] = df["total_mv"] * 1e8              # 亿 → 元，对齐东财口径
    return df[[*SPOT_COL_MAP.values()]]


def _spot_industry_map() -> dict:
    from . import baostock_source
    return baostock_source.industry_map()


def fetch_spot() -> pd.DataFrame:
    """全市场实时快照（东财→腾讯双源）：代码/名称/最新价/PE/PB/换手率/总市值 + 行业。

    两家快照接口都不含行业列，行业来自 baostock 全市场行业映射（一次调用）；
    映射失败时行业降级为空字符串，行业黑名单过滤自然放行，不中断整表。
    """
    df = None
    for name, fn in (("腾讯", _spot_tx), ("东财", _spot_em)):
        try:
            df = fn()
            if df is not None and not df.empty:
                log.info("全市场快照源[%s] %d 只", name, len(df))
                break
            log.warning("数据源[%s] 全市场快照为空", name)
        except Exception as e:
            log.warning("数据源[%s] 全市场快照失败: %s", name, e)
    if df is None or df.empty:
        raise RuntimeError("全市场快照全源失败（东财/腾讯）")
    try:
        ind = _spot_industry_map()
    except Exception as e:
        log.warning("行业映射失败（行业黑名单降级放行）: %s", e)
        ind = {}
    df["industry"] = df["symbol"].map(lambda s: ind.get(s, "")) if ind else ""
    return df


# ---------- 个股日K ----------

def _hist_east(symbol: str, start: str, end: str, adjust: str) -> pd.DataFrame:
    import akshare as ak
    # 新版 akshare（1.20.46+）已将 stock_zh_a_hist 更名为 stock_zh_a_hist_em，
    # 旧版无 _em 接口：按版本取用，避免改名后每次调用抛错空转重试浪费时间。
    fn = getattr(ak, "stock_zh_a_hist_em", None) or getattr(ak, "stock_zh_a_hist", None)
    if fn is None:
        raise RuntimeError("akshare 无个股日K接口")
    return _retry(fn, symbol=symbol, period="daily",
                  start_date=start, end_date=end, adjust=adjust)


def _hist_baostock(symbol: str, start: str, end: str, adjust: str) -> pd.DataFrame:
    from . import baostock_source
    return baostock_source.history(symbol, start, end)


def fetch_hist(symbol: str, start: str, end: str, adjust: str = "qfq") -> pd.DataFrame:
    """个股日K历史（前复权，东财→baostock），用于位置% 计算。start/end: '20251201'。"""
    import os
    if os.environ.get("GAO_GUXI_KLINE_OFFLINE") == "1":
        # 盘前无新bar或东财限流时用：跳过逐只重试，直接走缓存兜底
        raise RuntimeError(f"kline 离线开关生效，跳过拉取: {symbol}")
    df, _ = _try_sources([("东财", lambda s: _hist_east(s, start, end, adjust)),
                          ("baostock", lambda s: _hist_baostock(s, start, end, adjust))],
                         symbol, kind="kline")
    if df is None:
        raise RuntimeError(f"日K历史全源失败: {symbol}")
    return df


# ---------- 分红：东财 → 新浪 → baostock → Tushare(预留) ----------

def _div_east(symbol: str) -> pd.DataFrame:
    import akshare as ak
    df = _retry(ak.stock_fhps_detail_em, symbol=symbol)
    if df is not None and not df.empty and "每股股利" not in df.columns:
        # 东财新口径：「现金分红-现金分红比例」= 每10股派息(元) → 派生每股股利(元)
        # （12-03 实测：缺此派生列整条分红源链被校验拒收，80 只全 miss）
        ratio = df.get("现金分红-现金分红比例")
        if ratio is not None:
            df = df.copy()
            df["每股股利"] = pd.to_numeric(ratio, errors="coerce") / 10.0
    return df


def _div_sina(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_history_dividend_detail, symbol=symbol, indicator="分红")


def fetch_dividend(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """分红送配，多源容错。

    东财优先：新浪明细缺「每股股利」列会被校验拒收，且 _try_sources
    只看非空不看列名，新浪在前会堵住东财（12-02 实测）。
    """
    return _try_sources([("东财", _div_east), ("baostock", _div_baostock),
                         ("Tushare", _tushare_div)], symbol, kind="dividend")


def _tushare_div(symbol: str):
    from . import tushare_source
    return tushare_source.dividend(symbol)


def _div_baostock(symbol: str):
    from . import baostock_source
    return baostock_source.dividend(symbol)


# ---------- 财务：新浪 → 同花顺摘要 → baostock → Tushare(预留) ----------

def _fin_sina(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_financial_analysis_indicator, symbol=symbol, start_year="2022")


def _fin_ths(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_financial_abstract_ths, symbol=symbol, indicator="按报告期")


def fetch_financial(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """财务指标（ROE/资产负债率/净利润增速），多源容错。"""
    return _try_sources([("新浪", _fin_sina), ("同花顺", _fin_ths),
                         ("baostock", _fin_baostock),
                         ("Tushare", _tushare_fin)], symbol, kind="financial")


def _tushare_fin(symbol: str):
    from . import tushare_source
    return tushare_source.financial(symbol)


def _fin_baostock(symbol: str):
    from . import baostock_source
    return baostock_source.financial(symbol)


# ---------- 现金流：东财 → baostock → Tushare(预留) ----------

def _exchange_prefix(symbol: str) -> str:
    """'601398' → 'SH'；0/3开头→SZ，4/8→BJ。"""
    s = str(symbol).zfill(6)
    if s[0] in "03":
        return "SZ"
    if s[0] in "48":
        return "BJ"
    return "SH"


def _cf_east(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_cash_flow_sheet_by_report_em,
                  symbol=f"{_exchange_prefix(symbol)}{symbol}")


def _cf_tushare(symbol: str):
    from . import tushare_source
    return tushare_source.cashflow(symbol)


def fetch_cashflow(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """现金流量表，多源容错，用于净现比与 FCF 覆盖倍数。"""
    return _try_sources([("东财", _cf_east), ("baostock", _cf_baostock),
                         ("Tushare", _cf_tushare)], symbol, kind="cashflow")


def _cf_baostock(symbol: str):
    from . import baostock_source
    return baostock_source.cashflow(symbol)


# ---------- 估值历史（PB 分位） ----------

def _pb_hist_lg(symbol: str):
    """乐咕个股估值历史（新版 akshare 已移除该接口，hasattr 探测）。"""
    import akshare as ak
    return _retry(ak.stock_a_indicator_lg, symbol=symbol)


def _pb_hist_baostock(symbol: str):
    from . import baostock_source
    from datetime import datetime, timedelta
    start = (datetime.now() - timedelta(days=365 * 7)).strftime("%Y-%m-%d")
    end = datetime.now().strftime("%Y-%m-%d")
    return baostock_source.valuation_history(symbol, start, end)


def fetch_pb_history(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """个股估值历史：trade_date/pe/pb，用于 PB 分位。

    乐咕接口（stock_a_indicator_lg）在新版 akshare 已移除，
    改走 baostock 日K自带估值字段（pbMRQ/peTTM，免费无需注册）。
    """
    import akshare as ak
    sources = []
    if hasattr(ak, "stock_a_indicator_lg"):
        sources.append(("乐咕乐股", lambda s: _pb_hist_lg(s)))
    sources.append(("baostock", lambda s: _pb_hist_baostock(s)))
    return _try_sources(sources, symbol, kind="pb_hist")


# ---------- 宏观 ----------

def fetch_10y_yield(fallback: float = 2.0) -> float:
    """中国 10 年期国债收益率（%），失败用默认值。"""
    import akshare as ak
    try:
        df = _retry(ak.bond_zh_us_rate)
        return float(df.dropna(subset=["中国国债收益率10年"])["中国国债收益率10年"].iloc[-1])
    except Exception:
        return fallback
