# -*- coding: utf-8 -*-
"""缓存预填充脚本（本机手动运行，不进 Actions）。

按 build_snapshot 同样的预筛选出候选股，逐只用带 TTL 的缓存层拉取
五类数据（分红/财务/现金流/PB历史/日K），写入 backend/cache/。

数据源策略：直接走 fetcher 多源链（东财→腾讯/新浪/同花顺→Tushare 预留），
本机 IP 对东财高频请求易被限流，逐只节流 + 失败冷却。baostock 已移出
（12-03 账号被拉黑）。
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
# 第一段预筛与 snapshot.py 共用同一函数（改门槛两处自动同步，杜绝漏一处混入）
from app.snapshot import first_stage_candidates  # noqa: E402

cand = first_stage_candidates(spot, params)

symbols = [str(s).zfill(6) for s in cand["symbol"]]
print(f"预筛候选 {len(symbols)} / {len(spot)} 只，开始填充缓存", flush=True)

ttl_f = params.get("cache", {}).get("fundamental_ttl_days", 5)
ttl_pb = params.get("cache", {}).get("pb_hist_ttl_days", 5)
now = pd.Timestamp.now()

def fetch_fundamental(kind: str, sym: str):
    """基本面数据：直接走 fetcher 多源链（东财→Tushare 预留）。"""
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

def _kline_tickflow(sym: str, s: str, e: str):
    """TickFlow 托管 API 日K兜底（2026-12-08 新增）：前复权含成交额, 当日 bar 可用,
    托管服务无 IP 封禁。key 从 TICKFLOW_API_KEY 环境变量读取, 未配置返回 None 自动出池。"""
    import json as _json, os as _os, urllib.request
    key = _os.getenv("TICKFLOW_API_KEY")
    if not key:
        return None
    symbol = sym + (".SH" if sym.startswith(("6", "5", "9")) else ".SZ")
    url = f"https://api.tickflow.org/v1/klines?symbol={symbol}&period=1d&count=400&adjust=forward"
    try:
        req = urllib.request.Request(url, headers={"x-api-key": key, "User-Agent": "Mozilla/5.0"})
        d = _json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
        data = d.get("data") or {}
        ts_list = data.get("timestamp") or []
        if not ts_list:
            return None
        from datetime import datetime as _dt
        rows = [(_dt.fromtimestamp(t / 1000).strftime("%Y-%m-%d"),
                 data["high"][i], data["low"][i], data["close"][i])
                for i, t in enumerate(ts_list)]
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

def _kline_east(sym, s, e):
    return fetcher.fetch_hist(sym, s, e)

def _probe_kline_sources():
    """连通性+速度探测：小样本拉取 sz000001，按延迟升序返回可用源。"""
    from datetime import datetime, timedelta
    cands = [("tencent", _kline_tencent),
             ("east", _kline_east),
             ("tickflow", _kline_tickflow)]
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
