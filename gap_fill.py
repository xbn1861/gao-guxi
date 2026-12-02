# -*- coding: utf-8 -*-
"""针对性补缺脚本（本机手动运行）：绕开预筛，直接补齐缓存缺口标的。

背景：populate_cache.py 只处理当日预筛候选，掉出筛选的标的缓存缺口永远不补。
本脚本按缓存目录实际缺口直补：财务/PB/日K 走 baostock（无反爬限流），
分红 baostock→东财（跳过被校验拒收的新浪明细）。
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

from app import baostock_source, cache, fetcher
from app.params import load_params

params = load_params(refresh=True)
ttl_f = params.get("cache", {}).get("fundamental_ttl_days", 5)
ttl_pb = params.get("cache", {}).get("pb_hist_ttl_days", 5)

# ---- 找缺口（仅沪深主板 60/00 开头） ----
sets = {}
for d in ["dividend", "financial", "cashflow", "pb_hist", "kline"]:
    sets[d] = {p.stem for p in (ROOT / "backend/cache" / d).glob("*.json")
               if p.stem[:2] in ("60", "00")}
all5 = sets["dividend"] & sets["financial"] & sets["cashflow"] & sets["pb_hist"] & sets["kline"]
gap = sorted(sets["cashflow"] - all5)
print(f"补缺目标 {len(gap)} 只", flush=True)

today = datetime.now().strftime("%Y-%m-%d")
start400 = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d")
start7y = (datetime.now() - timedelta(days=365 * 7)).strftime("%Y-%m-%d")


def fetch_dividend(sym: str):
    """分红：baostock → 东财（跳过列名不匹配的新浪明细）。"""
    try:
        df = baostock_source.dividend(sym)
        if df is not None and not df.empty:
            return df
    except Exception:
        pass
    return fetcher._div_east(sym)


def fetch_kline(sym: str, start, end):
    s = start or start400
    df = baostock_source.history(sym, s, end)
    if df is None or df.empty:
        raise RuntimeError(f"baostock 日K空: {sym}")
    return df


ok_cnt, skip = 0, 0
for i, sym in enumerate(gap, 1):
    done = []
    for kind in ("dividend", "financial"):
        if sym in sets[kind]:
            continue
        if kind == "dividend":
            fn = lambda s=sym: fetch_dividend(s)
        else:
            fn = lambda s=sym: baostock_source.financial(s)
        try:
            df = cache.get_df(kind, sym, fn, ttl_f)
            if df is not None and not df.empty:
                done.append(kind)
        except Exception as e:
            print(f"[失败] {kind}/{sym}: {str(e)[:80]}", flush=True)
    if sym not in sets["pb_hist"]:
        try:
            df = cache.get_df("pb_hist", sym,
                              lambda s=sym: baostock_source.valuation_history(s, start7y, today),
                              ttl_pb)
            if df is not None and not df.empty:
                done.append("pb_hist")
        except Exception as e:
            print(f"[失败] pb_hist/{sym}: {str(e)[:80]}", flush=True)
    if sym not in sets["kline"]:
        try:
            df = cache.get_df_incremental(
                "kline", sym,
                lambda s, e, sy=sym: fetch_kline(sy, s, e),
                date_col="日期", max_stale_days=30)
            if df is not None and not df.empty:
                done.append("kline")
        except Exception as e:
            print(f"[失败] kline/{sym}: {str(e)[:80]}", flush=True)
    ok_cnt += len(done)
    print(f"[{i}/{len(gap)}] {sym} 补 {len(done)} 类", flush=True)

# ---- 最终核验 ----
for d in ["dividend", "financial", "cashflow", "pb_hist", "kline"]:
    sets[d] = {p.stem for p in (ROOT / "backend/cache" / d).glob("*.json")
               if p.stem[:2] in ("60", "00")}
all5 = sets["dividend"] & sets["financial"] & sets["cashflow"] & sets["pb_hist"] & sets["kline"]
print(f"完成：补 {ok_cnt} 类，五类齐全 {len(all5)}，仍缺 {len(sets['cashflow'] - all5)}", flush=True)
