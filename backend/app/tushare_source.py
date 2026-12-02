# -*- coding: utf-8 -*-
"""Tushare 预留备用数据源。

设置环境变量 TUSHARE_TOKEN 后自动启用；未配置时返回 None，
主流程静默回落到 AkShare 各源。接口变更只改这一个文件。
"""
import os
import time
from typing import Optional

import pandas as pd

_TOKEN_ENV = "TUSHARE_TOKEN"
_pro = None


def _api():
    """惰性初始化 pro_api；未配置 token 返回 None。"""
    global _pro
    token = os.getenv(_TOKEN_ENV)
    if not token:
        return None
    if _pro is None:
        import tushare as ts
        ts.set_token(token)
        _pro = ts.pro_api()
    return _pro


def to_ts_code(symbol: str) -> str:
    """'601398' → '601398.SH'；0/3开头→SZ，6→SH，4/8→BJ。"""
    symbol = str(symbol).zfill(6)
    if symbol[0] in "03":
        return f"{symbol}.SZ"
    if symbol[0] in "68":
        return f"{symbol}.SH"
    if symbol[0] in "48":
        return f"{symbol}.BJ"
    return f"{symbol}.SH"


def dividend(symbol: str) -> Optional[pd.DataFrame]:
    """分红数据（备用源）：列 ts_code/end_date/div_proc/cash_div_tax 等。"""
    pro = _api()
    if pro is None:
        return None
    for i in range(3):
        try:
            df = pro.dividend(ts_code=to_ts_code(symbol),
                              fields="ts_code,end_date,ann_date,div_proc,base_div_id,cash_div_tax")
            return df if df is not None else pd.DataFrame()
        except Exception:
            time.sleep(1 + i)
    return None


def financial(symbol: str) -> Optional[pd.DataFrame]:
    """财务指标（备用源）：roe/netprofit/负债率等。"""
    pro = _api()
    if pro is None:
        return None
    for i in range(3):
        try:
            df = pro.fina_indicator(ts_code=to_ts_code(symbol),
                                    fields="ts_code,end_date,roe,debt_to_assets,netprofit_yoy")
            return df if df is not None else pd.DataFrame()
        except Exception:
            time.sleep(1 + i)
    return None


# 现金流量表列名映射：Tushare → 东财口径（cleaner 统一按东财列名取数）
_CF_COL_MAP = {
    "n_cash_flow_act": "NETCASH_OPERATE",       # 经营活动产生的现金流量净额
    "n_income": "NETPROFIT",                    # 净利润
    "div_payref": "DIV_PAY",                    # 分配股利、利润或偿付利息支付的现金
    "construct_long_asset": "CONSTRUCT_LONG_ASSET",  # 购建长期资产支出（资本开支）
}


def cashflow(symbol: str) -> Optional[pd.DataFrame]:
    """现金流量表（备用源），列名映射为东财口径。"""
    pro = _api()
    if pro is None:
        return None
    for i in range(3):
        try:
            df = pro.cashflow(ts_code=to_ts_code(symbol),
                              fields=",".join(_CF_COL_MAP))
            if df is not None and not df.empty:
                return df.rename(columns=_CF_COL_MAP)
            return pd.DataFrame()
        except Exception:
            time.sleep(1 + i)
    return None
