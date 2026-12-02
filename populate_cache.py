# -*- coding: utf-8 -*-
"""缓存预填充脚本（本机手动运行，不进 Actions）。

按 build_snapshot 同样的预筛选出候选股，逐只用带 TTL 的缓存层拉取
五类数据（分红/财务/现金流/PB历史/日K），写入 backend/cache/。
与 Actions 的差别：逐只节流更保守，避免对同一接口高频连发。
"""
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd

from app import cache, fetcher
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
start = (now - pd.Timedelta(days=400)).strftime("%Y-%m-%d")
end = now.strftime("%Y-%m-%d")

ok_cnt, fail_cnt = 0, 0
for i, sym in enumerate(symbols, 1):
    done, fail = [], None
    try:
        for kind, fn, ttl in [
            ("dividend", lambda: fetcher.fetch_dividend(sym)[0], ttl_f),
            ("financial", lambda: fetcher.fetch_financial(sym)[0], ttl_f),
            ("cashflow", lambda: fetcher.fetch_cashflow(sym)[0], ttl_f),
            ("pb_hist", lambda: fetcher.fetch_pb_history(sym)[0], ttl_pb),
        ]:
            df = cache.get_df(kind, sym, fn, ttl)
            if df is not None and not df.empty:
                done.append(kind)
        # 日K：增量缓存（缓存存在只补缺失日，否则全量 400 天）
        kdf = cache.get_df_incremental(
            "kline", sym,
            lambda s, e: fetcher.fetch_hist(
                sym, s.replace("-", "") if s else start, e.replace("-", "")),
            date_col="日期",
            max_stale_days=params.get("cache", {}).get("kline_max_stale_days", 30))
        if kdf is not None and not kdf.empty:
            done.append("kline")
    except Exception as e:
        fail = f"{type(e).__name__}: {e}"
        fail_cnt += 1
    else:
        ok_cnt += 1
    if i % 10 == 0 or i == len(symbols):
        print(f"[{datetime.now():%H:%M:%S}] {i}/{len(symbols)} 最新 {sym} "
              f"完成 {len(done)}/5 类" + (f" | 失败: {fail}" if fail else ""), flush=True)
    time.sleep(0.8)   # 逐只节流，多源交替，避免对单一接口高频连发

print(f"完成：成功 {ok_cnt}，失败 {fail_cnt}", flush=True)
