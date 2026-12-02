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
    # PE 只做排除（亏损/缺失出局，量化画像 2026-12-02），不设估值上限
    & (spot["pe"].fillna(0) > 0)
    & (spot["pe"].fillna(0) <= pf.get("pe_max", 999.0))
    & (spot["turnover"].fillna(9) <= pf.get("turnover_max", 1.5))
    & (~blacklisted)
]
if pf.get("skip_st", True):
    cand = cand[~cand["name"].str.contains("ST")]
# 仅沪深主板：60/00 开头（沪主板/深主板），剔除科创板/创业板/北交所
cand = cand[cand["symbol"].astype(str).str.zfill(6).str.match(r"^(60|00)")]

symbols = [str(s).zfill(6) for s in cand["symbol"]]
print(f"预筛候选 {len(symbols)} / {len(spot)} 只，开始填充缓存", flush=True)

ttl_f = params.get("cache", {}).get("fundamental_ttl_days", 5)
ttl_pb = params.get("cache", {}).get("pb_hist_ttl_days", 5)
now = pd.Timestamp.now()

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


def _kline_tencent(sym: str, s: str, e: str):
    """腾讯 ifzq fqkline 日K兜底（2026-12-02 新增）：无key、数据到当日。
    北交所（4/8/920 开头）腾讯不覆盖，返回 None。节流1.5s/次防触发限流。"""
    import json as _json, urllib.request
    if sym.startswith(("4", "8", "920")):
        return None
    wait = _tencent_last[0] + 1.5 - time.time()
    if wait > 0:
        time.sleep(wait)
    _tencent_last[0] = time.time()
    pfx = ("sh" if sym.startswith(("6", "5", "9")) else "sz") + sym
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={pfx},day,,,400,qfq"
    try:
        d = _json.loads(urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read().decode())
        data = d["data"][pfx]
        bars = data.get("qfqday") or data.get("day") or []
        if not bars:
            return None
        rows = [(b[0],
                 float(b[3]) if len(b) > 3 and b[3] else None,
                 float(b[4]) if len(b) > 4 and b[4] else None,
                 float(b[2])) for b in bars]
        out = pd.DataFrame(rows, columns=["日期", "最高", "最低", "收盘"])
        def _iso(x):
            return None if x is None else (x if "-" in x else f"{x[:4]}-{x[4:6]}-{x[6:]}")
        s2, e2 = _iso(s), _iso(e)
        if s2:
            out = out[out["日期"] >= s2]
        if e2:
            out = out[out["日期"] <= e2]
        return out if not out.empty else None
    except Exception:
        return None


# ============ 日K源探测与兜底机制（2026-12-02）============
# 设计：启动时小样本探测各源连通性+速度 → 按延迟排序 → 依次使用；
# 某源异常（限流/断连/501）即冷却10分钟并立刻切下一源；空结果不封禁只切换。
# 通达信（pytdx/mootdx）实测本机 TCP 7701/7709 全不通，不进兜底池。
_KLINE_COOLDOWN = 600.0
_kline_blocked = {}          # 源名 -> 冷却截止时间戳
_kline_rank = None           # 探测后的源排序 [(name, fn)]
_tencent_last = [0.0]        # 腾讯节流锚点
_last_reprobe = [0.0]        # 上次重探时间（全源失败后自动重探，让解禁的源回池）

def _kline_baostock(sym, s, e):
    from datetime import datetime, timedelta
    if not s:   # 全量窗口：腾讯 501 时由 baostock 兜底，默认 400 天
        s = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d")
    df = baostock_source.history(sym, s, e)
    return df if df is not None and not df.empty else None

def _kline_east(sym, s, e):
    return fetcher.fetch_hist(sym, s, e)

def _probe_kline_sources():
    """连通性+速度探测：小样本拉取 sz000001，按延迟升序返回可用源。"""
    from datetime import datetime, timedelta
    cands = [("tencent", _kline_tencent),
             ("baostock", _kline_baostock),
             ("east", _kline_east)]
    # 动态窗口：近 30 天，跨年/跨节假日也能取到数据
    start = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    end = datetime.now().strftime("%Y-%m-%d")
    ok = []
    for name, fn in cands:
        t0 = time.time()
        try:
            df = fn("000001", start, end)
            if df is not None and not df.empty:
                ok.append((name, fn, time.time() - t0))
        except Exception:
            pass
    ok.sort(key=lambda x: x[2])
    return [(n, f) for n, f, _ in ok]

def fetch_kline(sym: str, s: str, e: str):
    """日K：探测排序 → 依次使用；源异常即冷却10分钟立刻切下一源。"""
    global _kline_rank
    if _kline_rank is None:
        _kline_rank = _probe_kline_sources()
        print(f"[源探测] 日K源排序: {[n for n, _ in _kline_rank]}", flush=True)
    now = time.time()
    last_err = None
    for name, fn in _kline_rank:
        if _kline_blocked.get(name, 0) > now:
            continue
        try:
            df = fn(sym, s, e)
            if df is not None and not df.empty:
                return df
        except Exception as ex:
            last_err = ex
            _kline_blocked[name] = time.time() + _KLINE_COOLDOWN
            print(f"[源切换] 日K源[{name}]异常，冷却10分钟: {str(ex)[:120]}", flush=True)
    # 全源失败且距上次探测超过10分钟 → 自动重探，让解禁的源回池
    if time.time() - _last_reprobe[0] > 600:
        _last_reprobe[0] = time.time()
        fresh = _probe_kline_sources()
        if fresh and [n for n, _ in fresh] != [n for n, _ in _kline_rank]:
            _kline_rank = fresh
            print(f"[源重探] 日K源排序更新: {[n for n, _ in fresh]}", flush=True)
    raise RuntimeError(f"日K历史全源失败: {sym}"
                       + (f" ({str(last_err)[:80]})" if last_err else "（全源空结果）"))


ok_cnt, fail_cnt = 0, 0
for i, sym in enumerate(symbols, 1):
    done, fail = [], None
    try:
        for kind in ("dividend", "financial", "cashflow"):
            df = cache.get_df(kind, sym,
                              lambda k=kind: fetch_fundamental(k, sym), ttl_f)
            if df is not None and not df.empty:
                done.append(kind)
        pb = None
        try:
            pb = cache.get_df("pb_hist", sym,
                              lambda: fetcher.fetch_pb_history(sym)[0], ttl_pb)
        except Exception:
            pb = None   # pb 失败（东财限流）不阻断后面的日K
        if pb is not None and not pb.empty:
            done.append("pb_hist")
        # 日K：增量缓存（缓存存在只补缺失日，否则全量 400 天）
        try:
            kdf = cache.get_df_incremental(
                "kline", sym,
                lambda s, e: fetch_kline(sym, s, e),
                date_col="日期",
                max_stale_days=params.get("cache", {}).get("kline_max_stale_days", 30))
            if kdf is not None and not kdf.empty:
                done.append("kline")
        except Exception as ke:
            print(f"[日K失败] {sym}: {str(ke)[:100]}", flush=True)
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
