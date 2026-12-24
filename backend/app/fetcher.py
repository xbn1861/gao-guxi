# -*- coding: utf-8 -*-
"""多数据源获取层。

- 每类数据定义源链（主源 → 备用源 → Tushare 预留），逐源尝试，
  全部失败返回 None 由上层降级，而不是抛错中断整表。
- 列名映射集中在这一层，接口随数据源改版变动时只改这里。
"""
import logging
import os
import time
from typing import Callable, List, Optional, Tuple

import pandas as pd

log = logging.getLogger(__name__)

SPOT_COL_MAP = {
    "代码": "symbol", "名称": "name", "最新价": "close",
    "市盈率-动态": "pe", "市净率": "pb", "换手率": "turnover",
    "总市值": "total_mv", "成交额": "amount",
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
    from .sanitize import sanitize_df
    for name, fn in providers:
        try:
            df = fn(symbol)
            if df is not None and not df.empty:
                if kind:
                    # 先清洗再校验：源脏值（%字符串/布尔占位/中文单位）在进校验前规范化
                    df, stats = sanitize_df(df)
                    if stats:
                        log.info("源数据预清洗[%s/%s]: %s", name, symbol, stats)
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
    if "amount" not in df.columns:
        df["amount"] = None   # 腾讯源无成交额列 → 预筛不做成交额过滤（缺失不误杀）
    return df[[*SPOT_COL_MAP.values()]]


def _spot_industry_map_ths() -> dict:
    """同花顺行业成分备用源：90 板块 × d.10jqka blockrank（一板一次拿全成分）。

    东财 push2 全域名限流时的兜底；需 hexin-v cookie（akshare 内置 ths.js 生成）。
    """
    import json
    import random
    import time
    import requests
    import py_mini_racer
    import akshare as ak
    from akshare.datasets import get_ths_js
    js = py_mini_racer.MiniRacer()
    js.eval(open(get_ths_js("ths.js")).read())
    v_cookie = js.call("v")
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/89.0",
        "Cookie": f"v={v_cookie}",
        "Referer": "https://q.10jqka.com.cn/",
    })
    out: dict = {}
    boards_done = 0
    boards = ak.stock_board_industry_name_ths()
    for name, code in zip(boards["name"], boards["code"]):
        try:
            r = s.get(f"https://d.10jqka.com.cn/v4/blockrank/{code}/199112/d1000.js",
                      timeout=15)
            t = r.text
            data = json.loads(t[t.index("(") + 1:t.rindex(")")])
            for item in data.get("items", []):
                sym = str(item.get("5", "")).zfill(6)
                if sym.isdigit() and len(sym) == 6:
                    out[sym] = name
        except Exception as e:
            log.warning("THS行业[%s] 失败: %s", name, e)
        boards_done += 1
        # 分批落盘（12-03 拍板）：每10板合并写一次，防运行中断只剩半截残片；
        # 门禁以下（<1000条）不写——半截映射当完整映射是 920xxx 残片根因
        if (boards_done % 10 == 0 and _industry_map_gate(out)):
            _industry_map_save(out)
        time.sleep(1.0 + random.random() * 0.5)
    return out


def _spot_industry_map_tf() -> dict:
    """TickFlow 申万二级池行业映射（备三，12-09 加）：东财 push2/push2his 整域封锁、
    同花顺 blockrank 502 时的托管 API 通路。

    GET /v1/universes 拿 CN_Equity_SW2_* 池清单（335 池）→ POST /v1/universes/batch
    分块批量取成员（100 池/次，~4 次，4430 只约 90s）；门禁同口径（≥1000 条）。
    key 读环境变量 TICKFLOW_API_KEY（local_update.sh source ~/.zshenv 注入），
    未配置直接抛错走缓存兜底。curl 子进程直连（urllib 拒默认 UA 403＋chunked 挂死）。
    """
    import json
    import random
    import subprocess
    key = os.environ.get("TICKFLOW_API_KEY", "")
    if not key:
        raise RuntimeError("TICKFLOW_API_KEY 未配置")
    api = "https://api.tickflow.org"

    def _get(url: str) -> dict:
        # urllib 读该接口 chunked 响应会挂死（实测 60s 超时），curl 同 URL 秒回 → 走 curl 子进程；
        # 单次偶发空返回（限流抖动）重试 2 次，仍失败返回 {} 由调用方跳过该池
        for i in range(3):
            r = subprocess.run(
                ["curl", "-s", "-m", "60", url, "-H", f"x-api-key: {key}",
                 "-H", "User-Agent: Mozilla/5.0"],
                capture_output=True, text=True)
            if r.stdout.strip():
                try:
                    return json.loads(r.stdout)
                except ValueError:
                    pass
            time.sleep(1.0 + i)
        return {}

    data = _get(f"{api}/v1/universes").get("data") or []
    pools = [u["id"] for u in data if str(u.get("id", "")).startswith("CN_Equity_SW2_")]
    out: dict = {}
    # 批量取池详情（100 池/次，~4 次拉完 4430 只）：逐池单拉 335 次太慢（12-09 实测）
    for i in range(0, len(pools), 100):
        chunk = pools[i:i + 100]
        body = json.dumps({"ids": chunk})
        r = subprocess.run(
            ["curl", "-s", "-m", "60", f"{api}/v1/universes/batch", "-X", "POST",
             "-H", f"x-api-key: {key}", "-H", "Content-Type: application/json",
             "-H", "User-Agent: Mozilla/5.0", "-d", body],
            capture_output=True, text=True)
        try:
            details = json.loads(r.stdout).get("data") or {}
        except ValueError:
            details = {}
        for pid, d in details.items():
            name = (d.get("name") or "").replace("SW2", "", 1)
            for sym in d.get("symbols") or []:
                code = str(sym).split(".")[0].zfill(6)
                if code.isdigit() and len(code) == 6:
                    out[code] = name
        time.sleep(0.5)
    return out


def _industry_map_cache_path():
    import json
    from pathlib import Path
    return Path(__file__).resolve().parent.parent / "cache" / "industry_map.json"


# 映射条目数门禁（12-03 拍板）：全市场映射正常 ≥5000 条（沪深全部主板）；
# 半截映射（如 THS 中断残片 920xxx 100 条）不得落盘、旧缓存低于门限视为无效
INDUSTRY_MAP_MIN_ENTRIES = 1000

# 手工兜底映射（源覆盖不全时用）：东财 clist f100 / THS / TickFlow 三个源都没收到的
# 个股，人工核实来源后在此登记，merge 发生在「落盘前」和「读缓存返回前」两处——
# 否则次日源刷新会把补丁覆盖掉（12-14 华域汽车实测：clist 漏收导致行业列空白、
# 走 overall_fallback 分组、弱周期 3 分拿不到）。只收录已核实条目，勿凭印象加。
INDUSTRY_MAP_PATCH = {
    "600741": "汽车零部件",  # 华域汽车；东财 f127 2026-12-14 核实，clist f100 漏收
    "603368": "医药商业",    # 柳药集团；东财 f127 2026-12-24 核实（push2 stock/get 直取），clist 漏收
}


def _industry_map_apply_patch(m: dict) -> dict:
    """把手工兜底条目并进映射；源已给出的值不覆盖（源更权威）。"""
    out = dict(m or {})
    for code, name in INDUSTRY_MAP_PATCH.items():
        out.setdefault(code, name)
    return out


# 覆盖率回退门禁（12-14 加，实测教训）：部分源只覆盖若干板块（THS blockrank 缺
# 银行板块、TickFlow 池清单也不全），条目数仍能过 1000 门禁，却把旧的全量映射
# 覆盖成残片——当日表内 10 行行业整列空白、industry_unknown 从 1 涨到 10。
# 因此新映射条目数低于旧缓存 95% 时视为回退，保留旧缓存。
INDUSTRY_MAP_REGRESSION_RATIO = 0.95


def _industry_map_is_regression(new: dict, old: dict) -> bool:
    if not new or not old:
        return False
    return len(new) < len(old) * INDUSTRY_MAP_REGRESSION_RATIO


def _industry_map_gate(m: dict) -> bool:
    return bool(m) and len(m) >= INDUSTRY_MAP_MIN_ENTRIES


def _industry_map_save(m: dict) -> None:
    import json
    try:
        p = _industry_map_cache_path()
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(m, ensure_ascii=False))
    except Exception:
        pass


def _spot_industry_map() -> dict:
    """全市场行业映射：东财 clist f100 主源 → 同花顺成分备用源 → 上次成功映射兜底。

    替代已失效的 baostock 行业映射（12-03 账号被拉黑）。任一源成功且过条目数
    门禁才落盘 cache/industry_map.json；全失败读上次成功映射（push2 对本机
    IP 间歇性限流），旧缓存低于门限（半截残片）视为无效，都没有才降级为空。
    """
    import json
    cache_file = _industry_map_cache_path()

    out = _spot_industry_map_em()
    if not _industry_map_gate(out):
        try:
            out = _spot_industry_map_ths()
        except Exception as e:
            # THS 异常（如 py_mini_racer 原生库缺失）不得跳过缓存兜底（12-03 实测）
            log.warning("THS行业映射失败: %s", e)
        if not _industry_map_gate(out):
            try:
                out = _spot_industry_map_tf()
            except Exception as e:
                # TickFlow 异常（key 未配置/接口超时）同样走缓存兜底（12-09 加）
                log.warning("TickFlow行业映射失败: %s", e)
            if not _industry_map_gate(out):
                out = {}
    if _industry_map_gate(out):
        old = {}
        if cache_file.exists():
            try:
                old = json.loads(cache_file.read_text())
            except Exception:
                old = {}
        if _industry_map_is_regression(out, old):
            log.warning("行业映射覆盖率回退(%d < 旧缓存 %d×%.0f%%)，保留旧缓存",
                        len(out), len(old), INDUSTRY_MAP_REGRESSION_RATIO * 100)
            if _industry_map_gate(old):
                return _industry_map_apply_patch(old)
        out = _industry_map_apply_patch(out)
        _industry_map_save(out)
        return out
    if cache_file.exists():
        try:
            m = json.loads(cache_file.read_text())
            if _industry_map_gate(m):
                return _industry_map_apply_patch(m)
        except Exception:
            pass
    return _industry_map_apply_patch({})


def _spot_industry_map_em() -> dict:
    """东财 clist 全市场行业映射：f12 代码 → f100 行业，翻页拉全市场。

    服务端单页实际最多返回 100 条（pz 传多大都一样，5500 只要 ~55 页），
    逐页 0.3s+抖动节流防触发限流；Session 复用 TCP/TLS 连接。
    push2 系被限流是 IP 级全镜像同封，主机轮换只在连接被断（非 429）时
    换下一个镜像试整轮（12-03 拍板），不做页级重试（限流期重试延长封禁）。
    """
    import random
    import time
    import requests
    hosts = ["push2.eastmoney.com", "1.push2.eastmoney.com",
             "2.push2.eastmoney.com", "90.push2.eastmoney.com"]
    out: dict = {}
    for host in hosts:
        s = requests.Session()
        s.headers.update({"User-Agent": "Mozilla/5.0"})
        url = f"https://{host}/api/qt/clist/get"
        try:
            for pn in range(1, 80):
                r = s.get(url, params={
                    "pn": pn, "pz": 100, "po": 1, "np": 1, "fltt": 2, "invt": 2,
                    "fid": "f12", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048",
                    "fields": "f12,f100"}, timeout=30)
                diff = (r.json().get("data") or {}).get("diff") or []
                for d in diff:
                    out[str(d["f12"])] = d.get("f100") or ""
                if len(diff) < 100:
                    break
                time.sleep(0.3 + random.random() * 0.4)
        except requests.RequestException as e:
            log.warning("EM行业映射[%s] 失败: %s", host, e)
            out = {}
            continue
        s.close()
        if out:
            break
    return out


def fetch_spot() -> pd.DataFrame:
    """全市场实时快照（东财→腾讯双源）：代码/名称/最新价/PE/PB/换手率/总市值 + 行业。

    两家快照接口都不含行业列，行业来自东财 clist f100 行业映射（一次调用）；
    映射失败时行业降级为空字符串，行业黑名单过滤自然放行，不中断整表。
    """
    df = None
    spot_source = ""
    for name, fn in (("腾讯", _spot_tx), ("东财", _spot_em)):
        try:
            df = fn()
            if df is not None and not df.empty:
                log.info("全市场快照源[%s] %d 只", name, len(df))
                spot_source = name
                break
            log.warning("数据源[%s] 全市场快照为空", name)
        except Exception as e:
            log.warning("数据源[%s] 全市场快照失败: %s", name, e)
    if df is None or df.empty:
        raise RuntimeError("全市场快照全源失败（东财/腾讯）")
    df.attrs["spot_source"] = spot_source  # PE 口径标记用（腾讯=TTM/东财=动态）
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
    # 东财 push2/F10 限流源：失败即停不重试（重试探测会续长封禁，2026-12-03 纪律）
    return _retry(fn, n=1, symbol=symbol, period="daily",
                  start_date=start, end_date=end, adjust=adjust)


_tencent_last = [0.0]        # 腾讯节流锚点


def _hist_tencent(symbol: str, start: str, end: str, adjust: str = "qfq") -> "pd.DataFrame | None":
    """腾讯 ifzq fqkline 日K兜底（2026-12-07 新增）：东财 push2 IP 封禁期间的活源。

    无 key、数据到当日；北交所（4/8/920 开头）腾讯不覆盖，返回 None。
    节流 1.5s/次防隐性限流（ifzq 几百只连拉会 501）。列结构与东财口径一致：
    日期/最高/最低/收盘（与 kline 缓存行结构相同）。
    """
    import json as _json
    import time as _time
    import urllib.request
    if symbol.startswith(("4", "8", "920")):
        return None
    wait = _tencent_last[0] + 1.5 - _time.time()
    if wait > 0:
        _time.sleep(wait)
    _tencent_last[0] = _time.time()
    pfx = ("sh" if symbol.startswith(("6", "5", "9")) else "sz") + symbol
    url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
           f"param={pfx},day,,,400,qfq")
    d = _json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
        timeout=15).read().decode())
    data = d["data"][pfx]
    bars = data.get("qfqday") or data.get("day") or []
    if not bars:
        return None
    rows: list = [(b[0],
                   float(b[3]) if len(b) > 3 and b[3] else None,
                   float(b[4]) if len(b) > 4 and b[4] else None,
                   float(b[2])) for b in bars]
    out = pd.DataFrame(rows, columns=["日期", "最高", "最低", "收盘"])

    def _iso(x):
        return None if x is None else (x if "-" in x else f"{x[:4]}-{x[4:6]}-{x[6:]}")

    s2, e2 = _iso(start), _iso(end)
    if s2:
        out = out[out["日期"] >= s2]
    if e2:
        out = out[out["日期"] <= e2]
    if out.empty:
        return None
    return out


def fetch_hist(symbol: str, start: str, end: str, adjust: str = "qfq") -> pd.DataFrame:
    """个股日K历史（前复权，东财→腾讯兜底），用于位置% 计算。start/end: '20251201'。

    12-07 修：不走 _try_sources——其 MIN_ROWS(kline)=5 源级校验会拒掉
    增量区间的小 df（3 根 bar），致日K增量永远失败；校验交给
    get_df_incremental 的合并层（合并后全历史 ≥5 根，口径不变）。
    """
    import os
    if os.environ.get("GAO_GUXI_KLINE_OFFLINE") == "1":
        # 盘前无新bar或东财限流时用：跳过逐只重试，直接走缓存兜底
        raise RuntimeError(f"kline 离线开关生效，跳过拉取: {symbol}")
    last_err: Exception | None = None
    for name, fn in [("东财", lambda s: _hist_east(s, start, end, adjust)),
                     ("腾讯", lambda s: _hist_tencent(s, start, end, adjust))]:
        try:
            df = fn(symbol)
            if df is not None and not df.empty:
                return df
            log.debug("日K[%s] %s 源空结果", symbol, name)
        except Exception as e:  # 单源失败即停不重试（限流纪律），直接切下一源
            last_err = e
            log.warning("日K源[%s] %s 失败: %s", name, symbol, e)
    raise RuntimeError(f"日K历史全源失败: {symbol}（last: {type(last_err).__name__}）")


# ---------- 分红：东财 → Tushare(预留) ----------

def _div_east(symbol: str) -> pd.DataFrame:
    import akshare as ak
    df = _retry(ak.stock_fhps_detail_em, n=1, symbol=symbol)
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
    return _try_sources([("东财", _div_east),
                         ("Tushare", _tushare_div)], symbol, kind="dividend")


def _tushare_div(symbol: str):
    from . import tushare_source
    return tushare_source.dividend(symbol)


# ---------- 财务：新浪 → 同花顺摘要 → Tushare(预留) ----------

def _fin_sina(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_financial_analysis_indicator, symbol=symbol, start_year="2022")


def _fin_ths(symbol: str) -> pd.DataFrame:
    import akshare as ak
    return _retry(ak.stock_financial_abstract_ths, symbol=symbol, indicator="按报告期")


def fetch_financial(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """财务指标（ROE/资产负债率/净利润增速），多源容错。"""
    return _try_sources([("新浪", _fin_sina), ("同花顺", _fin_ths),
                         ("Tushare", _tushare_fin)], symbol, kind="financial")


def _tushare_fin(symbol: str):
    from . import tushare_source
    return tushare_source.financial(symbol)


# ---------- 现金流：东财 → Tushare(预留) ----------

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
    return _retry(ak.stock_cash_flow_sheet_by_report_em, n=1,
                  symbol=f"{_exchange_prefix(symbol)}{symbol}")


def _cf_tushare(symbol: str):
    from . import tushare_source
    return tushare_source.cashflow(symbol)


def _cf_ths(symbol: str) -> pd.DataFrame:
    """同花顺现金流量表备源（12-08 南哥点单，数据源三级分类）：列名映射到东财口径。

    THS 数值为「840.59亿」中文单位——由 cache.get_df 链的 sanitize_df（亿→元）统一清洗；
    分红支出映射 ASSIGN_DIVIDEND_PORFIT（含利息口径，cleaner 已有 DIV_PAY 缺失回退）。
    """
    import akshare as ak
    df = _retry(ak.stock_financial_cash_ths, symbol=symbol, indicator="按报告期")
    if df is None or df.empty:
        return df
    col_ocf = next((c for c in df.columns if "经营活动产生的现金流量净额" in c), None)
    col_div = next((c for c in df.columns if "分配股利、利润或偿付利息" in c), None)
    if not col_ocf or "报告期" not in df.columns:
        return pd.DataFrame()
    rename = {"报告期": "REPORT_DATE", col_ocf: "NETCASH_OPERATE"}
    if col_div:
        rename[col_div] = "ASSIGN_DIVIDEND_PORFIT"
    return df[["报告期", col_ocf] + ([col_div] if col_div else [])].rename(columns=rename)


def fetch_cashflow(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """现金流量表，多源容错，用于净现比与 FCF 覆盖倍数。"""
    return _try_sources([("东财", _cf_east),
                         ("同花顺", _cf_ths),
                         ("Tushare", _cf_tushare)], symbol, kind="cashflow")


# ---------- 估值历史（PB 分位） ----------

def _pb_hist_lg(symbol: str):
    """乐咕个股估值历史（新版 akshare 已移除该接口，hasattr 探测）。"""
    import akshare as ak
    return _retry(ak.stock_a_indicator_lg, symbol=symbol)


def _pb_hist_em(symbol: str) -> pd.DataFrame:
    """东财个股估值历史（stock_value_em）：数据日期/市净率 → trade_date/pb。"""
    import akshare as ak
    df = _retry(ak.stock_value_em, n=1, symbol=symbol)
    if df is None or df.empty:
        return df
    df = df.rename(columns={"数据日期": "trade_date", "市净率": "pb"})
    return df[["trade_date", "pb"]]


def fetch_pb_history(symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """个股估值历史：trade_date/pb，用于 PB 分位。

    乐咕接口（stock_a_indicator_lg）在新版 akshare 已移除，baostock 已移出
    （12-03 账号被拉黑），改走东财 stock_value_em（日频 PB 历史，7 年+）。
    """
    import akshare as ak
    sources = [("东财估值", _pb_hist_em)]
    if hasattr(ak, "stock_a_indicator_lg"):
        sources.insert(0, ("乐咕乐股", lambda s: _pb_hist_lg(s)))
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
