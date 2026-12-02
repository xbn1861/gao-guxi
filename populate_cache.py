# -*- coding: utf-8 -*-
"""缓存预填充脚本（本机手动运行，不进 Actions）。

按 build_snapshot 同样的预筛选出候选股，逐只用带 TTL 的缓存层拉取
五类数据（分红/财务/现金流/PB历史/日K），写入 backend/cache/。

填充期数据源策略：baostock 优先（自建服务器无反爬限流、速度快），
东财兜底——本机 IP 对东财高频请求易被限流。
"""
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd

from app import baostock_source, cache, fetcher
from app.params import load_params

params = load_params(refresh=True)
pf = params.get("prefilter", {})
blacklist = set(params.get("vetoes", {}).get("industry_blacklist", []))

spot = fetcher.fetch_spot()
ind = spot["industry"].fillna("")
blacklisted = ind.apply(lambda x: any(k in x for k in blacklist))
cand = spot[
    (spot["pb"].fillna(9) <= pf.get("pb_max", 1.3))
    & (spot["pe"].fillna(999) <= pf.get("pe_max", 25.0))
    & (spot["turnover"].fillna(9) <= pf.get("turnover_max", 1.5))
    & (~blacklisted)
]
if pf.get("skip_st", True):
    cand = cand[~cand["name"].str.contains("ST")]

symbols = [str(s).zfill(6) for s in cand["symbol"]]
print(f"预筛候选 {len(symbols)} / {len(spot)} 只，开始填充缓存", flush=True)

ttl_f = params.get("cache", {}).get("fundamental_ttl_days", 5)
ttl_pb = params.get("cache", {}).get("pb_hist_ttl_days", 5)
now = pd.Timestamp.now()
start400 = (now - pd.Timedelta(days=400)).strftime("%Y%m%d")

BS_FN = {"dividend": baostock_source.dividend,
         "financial": baostock_source.financial,
         "cashflow": baostock_source.cashflow}


def fetch_fundamental(kind: str, sym: str):
    """填充期 baostock 优先（无反爬限流），空结果回退 fetcher 多源链。"""
    try:
        df = BS_FN[kind](sym)
        if df is not None and not df.empty:
            return df
    except Exception:
        pass
    return getattr(fetcher, f"fetch_{kind}")(sym)[0]


def fetch_kline(sym: str, s: str, e: str):
    """日K：baostock 优先，空结果回退 fetcher 多源链（东财→baostock）。"""
    df = baostock_source.history(sym, s, e)
    if df is not None and not df.empty:
        return df
    return fetcher.fetch_hist(sym, s, e)


ok_cnt, fail_cnt = 0, 0
for i, sym in enumerate(symbols, 1):
    done, fail = [], None
    try:
        for kind in ("dividend", "financial", "cashflow"):
            df = cache.get_df(kind, sym,
                              lambda k=kind: fetch_fundamental(k, sym), ttl_f)
            if df is not None and not df.empty:
                done.append(kind)
        pb = cache.get_df("pb_hist", sym,
                          lambda: fetcher.fetch_pb_history(sym)[0], ttl_pb)
        if pb is not None and not pb.empty:
            done.append("pb_hist")
        # 日K：增量缓存（缓存存在只补缺失日，否则全量 400 天）
        kdf = cache.get_df_incremental(
            "kline", sym,
            lambda s, e: fetch_kline(sym, s, e),
            date_col="日期",
            max_stale_days=params.get("cache", {}).get("kline_max_stale_days", 30))
        if kdf is not None and not kdf.empty:
            done.append("kline")
    except Exception as e:
        fail = f"{type(e).__name__}: {e}"
        fail_cnt += 1
    else:
        ok_cnt += 1
    if i % 20 == 0 or i == len(symbols):
        print(f"[{datetime.now():%H:%M:%S}] {i}/{len(symbols)} 最新 {sym} "
              f"完成 {len(done)}/5 类" + (f" | 失败: {fail}" if fail else ""), flush=True)
    time.sleep(0.5)   # 逐只节流

print(f"完成：成功 {ok_cnt}，失败 {fail_cnt}", flush=True)
