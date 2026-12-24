# -*- coding: utf-8 -*-
"""每日一表主流程：预筛 → 多源拉取 → 清洗 → 打标打分分类 → 落库 + Redis 缓存。

第二阶段：全部策略阈值来自 strategy_params.json；数据缺失降级不报错；
异常高息触发警报；结果写入 daily_snapshots 支撑回测。
"""
import json
import logging
import time
from datetime import date
from pathlib import Path

import pandas as pd

from . import cache, classifier, cleaner, fetcher, scoring
from .models import DailySnapshot, SessionLocal
from .params import bonus_max, load_params

log = logging.getLogger(__name__)

# 日K增量失败留痕（12-07）：东财 push2 IP 封禁曾致日K停更 4 天无人发现（静默 except）
KLINE_FAILS: dict = {}

ROOT = Path(__file__).resolve().parent.parent.parent  # 仓库根目录


_FI_INDUSTRY_KEYS = ("银行", "保险", "货币金融服务")
_FI_NAME_KEYS = ("银行", "保险", "人寿", "财险", "养老险", "健康险", "货币金融服务")


def _fi_hit(industry: str, name: str = "") -> bool:
    """银保判定（阶段4）：行业命中为主；行业映射缺失（industry空）时名称兜底——
    防映射失败时银保豁免失效、净现比被误标数据缺失压分（12-03 拍板修复）。"""
    industry, name = str(industry or ""), str(name or "")
    if industry and any(k in industry for k in _FI_INDUSTRY_KEYS):
        return True
    if not industry and any(k in name for k in _FI_NAME_KEYS):
        return True
    return False


def _is_insurance(symbol: str, industry: str, name: str, params: dict) -> bool:
    """保险显式豁免判定（12-24 立）：保险集团经营现金流口径不适用，净现比/覆盖倍数
    结构性不可得——名单内或行业/名称命中保险词即豁免，行级标 na_insurance。

    名单在 strategy_params.json value_gate.insurance_symbols，避免只靠名称（中国平安
    这类不含"保险"二字）漏判、也避免按行业空就误放行。
    """
    listed = (params.get("value_gate", {}) or {}).get("insurance_symbols") or []
    if str(symbol) in {str(s) for s in listed}:
        return True
    text = f"{industry or ''}{name or ''}"
    return any(k in text for k in ("保险", "人寿", "财险", "养老险", "健康险", "再保险"))


def first_stage_candidates(spot: pd.DataFrame, params: dict) -> pd.DataFrame:
    """第一段行情宽松筛（snapshot.py 与 populate_cache.py 共用，改门槛自动同步）。

    PB≤1.3 · PE>0（亏损排除）· PE_TTM 上限（默认20，银行/保险分组阈值）·
    换手≤1.5% · 沪深主板 · 剔ST/夕阳行业黑名单。
    """
    pf = params.get("prefilter", {})
    ind = spot["industry"].fillna("")
    blacklist = set(params.get("vetoes", {}).get("industry_blacklist", []))
    blacklisted = ind.apply(lambda x: any(k in x for k in blacklist))
    # PE_TTM 上限激活（默认20）：避免低PB高PE价值陷阱；银行/保险用行业分组阈值
    pe_max = pf.get("pe_max", 20.0)
    pe_max_fi = pf.get("pe_max_fi", 30.0)
    is_fi = pd.Series([_fi_hit(i, n) for i, n in zip(spot["industry"], spot["name"])],
                      index=spot.index)
    pe_cap = pd.Series(pe_max, index=spot.index)
    pe_cap[is_fi] = pe_max_fi
    cand = spot[
        (spot["pb"].fillna(9) <= pf.get("pb_max", 1.3))
        & (spot["pe"].fillna(0) > 0)      # PE 只做亏损排除（缺失出局）
        & (spot["pe"].fillna(0) <= pe_cap)
        & (spot["turnover"].fillna(9) <= pf.get("turnover_max", 1.5))
        & (~blacklisted)
    ]
    if pf.get("skip_st", True):
        cand = cand[~cand["name"].str.contains("ST")]
    # 流动性过滤：成交额下限（元）避免只卡低换手的流动性陷阱——缺失不误杀；
    # 停牌（最新价缺失/非正）剔除
    if "amount" in spot.columns:
        amt = pd.to_numeric(spot["amount"], errors="coerce").reindex(cand.index)
        cand = cand[amt.isna() | (amt >= pf.get("amount_min", 5000000.0))]
    if pf.get("skip_suspended", True):
        cand = cand[cand["close"].notna() & (cand["close"] > 0)]
    # 仅沪深主板：60/00 开头（剔除科创板/创业板/北交所）
    return cand[cand["symbol"].astype(str).str.zfill(6).str.match(r"^(60|00)")]


def build_metrics(r: pd.Series, now: pd.Timestamp, params: dict) -> scoring.Metrics:
    """对单只候选股多源拉取并组装 Metrics（缺失降级，不报错）。

    慢变数据（分红/财务/现金流）走带 TTL 的本地缓存（增量更新）；
    日K 类（PB 历史/位置%）仅当日缓存，收盘价每天变。
    """
    symbol = str(r["symbol"]).zfill(6)
    price = float(r["close"]) if pd.notna(r["close"]) else 0.0

    ttl_f = params.get("cache", {}).get("fundamental_ttl_days", 5)
    ttl_pb = params.get("cache", {}).get("pb_hist_ttl_days", 5)

    # 多源：分红、财务、现金流（净现比/FCF覆盖的数据来源）——带 TTL 缓存
    div_df = cache.get_df("dividend", symbol,
                          lambda: fetcher.fetch_dividend(symbol)[0], ttl_f)
    fin_df = cache.get_df("financial", symbol,
                          lambda: fetcher.fetch_financial(symbol)[0], ttl_f)
    cash_df = cache.get_df("cashflow", symbol,
                           lambda: fetcher.fetch_cashflow(symbol)[0], ttl_f)
    div = cleaner.dividend_metrics(div_df, price, now,
                                   window_years=params.get("vetoes", {})
                                   .get("div_gap", {}).get("window_years", 5))
    ratios = cleaner.financial_ratios(fin_df)
    ocf_to_np, fcf_cover, payout_ratio = cleaner.cashflow_metrics(cash_df)
    # 分红率兜底口径：现金流量表原始金额缺失时用 DPS/EPS（最近完整财年）
    if payout_ratio is None:
        dps, fy0 = div.get("dps"), div.get("fy0")
        if dps and fy0:
            eps = cleaner.eps_for_fy(fin_df, fy0)
            if eps and eps > 0:
                payout_ratio = round(dps / eps * 100, 2)

    # 估值历史 → PB 分位（防价值陷阱）——PB 分位是慢变量，5 天 TTL 足够
    pb_hist = cache.get_df("pb_hist", symbol,
                           lambda: fetcher.fetch_pb_history(symbol)[0], ttl_pb)
    pb_val = float(r["pb"]) if pd.notna(r["pb"]) else None
    pct_rule = params.get("pb_percentile", {})
    pb_pct = cleaner.pb_percentile(pb_hist, pb_val,
                                   window_years=pct_rule.get("window_years", 5))

    # 位置%：多源失败 → None——增量缓存（每天只补缺失日，不重拉全段历史）
    try:
        full_start = (now - pd.Timedelta(days=400)).strftime("%Y-%m-%d")
        hist = cache.get_df_incremental(
            "kline", symbol,
            lambda s, e: fetcher.fetch_hist(
                symbol, s.replace("-", "") if s else full_start,
                e.replace("-", "")),
            date_col="日期",
            max_stale_days=params.get("cache", {}).get("kline_max_stale_days", 30))
        pos = cleaner.price_position(hist)
    except Exception as e:
        # 12-07 留痕：增量失败不再静默——计数上抛 data.json（kline_stale_count）
        pos = None
        KLINE_FAILS[symbol] = f"{type(e).__name__}: {e}"
        log.warning("日K增量失败[%s]，位置%%置 None: %s", symbol, e)

    # 可持续股息率：近3年现金分红中位数(或最低)/当前总市值。
    # 追加约束3：总市值用快照已拉取的 total_mv，不新增拉取；股本恒定时
    # 等价于 每股分红中位数/现价（口径局限：股本变动时为近似）。
    vg_cfg = params.get("value_gate", {})
    sus_mode = vg_cfg.get("sustainable_mode", "median")
    sus = cleaner.div_per_share_stats(
        div_df, now, years=int(vg_cfg.get("sustainable_years", 3)))
    per_share_val = sus.get(sus_mode)
    if per_share_val is None and sus_mode != "min":
        # 中位数不可得 → 保守口径（近3年最低）并标记
        per_share_val = sus.get("min")
        sus_mode = "min"
    sustainable_yield = None
    yield_basis = None
    if per_share_val is not None:
        total_mv = float(r.get("total_mv")) if pd.notna(r.get("total_mv")) else None
        if total_mv and price:
            shares = total_mv / price
            sustainable_yield = round(per_share_val * shares / total_mv * 100, 2)
            yield_basis = f"{sus_mode}_3y"

    # 营收稳定性（strategy-step7 方案A拍板 12-03）：放宽避免正常经营波动误杀——
    # 近3年营收CAGR < -5% 或 近4报告期≥3期下滑且单期幅度>5% 才出局；
    # 数据缺失标 revenue_unknown 放行（缺失≠0、不误杀）
    rs_cfg = vg_cfg.get("revenue_stability", {})
    rs = cleaner.revenue_stability_stats(
        fin_df, cagr_years=int(rs_cfg.get("revenue_cagr_years", 3)),
        decline_periods=int(rs_cfg.get("revenue_decline_periods", 4)))
    revenue_decline_flag = None
    if rs["decline_count"] is not None:
        revenue_decline_flag = (
            rs["decline_count"] >= int(rs_cfg.get("revenue_decline_threshold", 3))
            and (rs.get("max_decline") or 0)
            > float(rs_cfg.get("revenue_decline_pct", 5.0)))
    revenue_basis = ("revenue_unknown"
                     if rs["cagr"] is None and rs["decline_count"] is None else None)

    # 盈利质量校验（strategy-step7）：近3年OCF中位数 ≥ 近3年现金分红总额中位数；
    # 数据缺失标 ocf_cover_basis=na 放行；银保经营现金流结构性失真（存款计入
    # 流出），口径不适用 → na_bank_insurance 豁免（与覆盖约束银保豁免同口径）
    ocf_div = cleaner.ocf_div_cover_3y(
        cash_df, div_df, years=int(vg_cfg.get("ocf_cover_div_years", 3)))
    is_bank_fi = _fi_hit(str(r.get("industry", "")), str(r.get("name", "")))
    if is_bank_fi:
        ocf_cover_div_3y = None
        ocf_cover_basis = "na_bank_insurance"
    elif ocf_div["ocf_med"] is None or ocf_div["div_med"] is None:
        ocf_cover_div_3y = None
        ocf_cover_basis = "na"
    else:
        ocf_cover_div_3y = ocf_div["ocf_med"] >= ocf_div["div_med"]
        ocf_cover_basis = None

    # 覆盖约束数据：近3年 OCF/FCF/分红支出 中位数 → 覆盖倍数
    coverage_ocf, _coverage_fcf_unused, _div_med = cleaner.coverage_metrics_3y(cash_df)
    # 12-24 裁决：FCF 覆盖已从评分与门槛里彻底摘除，只保留 OCF 单口径
    if _div_med and coverage_ocf is not None:
        coverage_ocf = round(coverage_ocf / _div_med, 2)
    else:
        coverage_ocf = None

    # 多年化成长（阶段3）：近3年分红/净利 CAGR，缺失降级单年并标记 basis；
    # 净现比近3年中位数（单年 ocf_to_np 保留展示）
    gy = int(params.get("growth_years", 3))
    dg = cleaner.div_growth_stats(div_df, now, years=gy)
    ng = cleaner.np_growth_stats(fin_df, years=gy)
    div_growth_cagr, div_growth_basis = dg["cagr"], dg["basis"]
    np_growth_cagr, np_growth_basis = ng["cagr"], ng["basis"]
    np_growth_note = ng["note"]
    ocf_to_np_3y = cleaner.cash_quality_3y(cash_df, years=gy)

    # PB 低位加分阻断原因（阶段3任务5）：条件不满足时显式标记，不静默
    roe_3y_val = cleaner.roe_3y_avg(fin_df, now)
    pb_bonus_blocked_reason = scoring.pb_bonus_block_reason(
        pb_pct, roe_3y_val, div.get("div_yoy"), coverage_ocf, params)

    industry = str(r.get("industry", ""))
    # 银保判定（阶段4）：豁免净现比+FCF+覆盖稳定性，行级显式标 na_bank_insurance；
    # 非银保但 FCF/净现比缺失（数据缺失）→ na_field_missing（阶段6拍板：缺失≠0分）
    is_bank = _fi_hit(industry, str(r["name"]))
    is_insurance = _is_insurance(symbol, industry, str(r["name"]), params)
    if is_insurance:
        na_basis = "na_insurance"        # 12-24 起保险显式豁免（不再走"缺失放行"）
    elif is_bank:
        na_basis = "na_bank_insurance"
    elif ocf_to_np is None or fcf_cover is None:
        na_basis = "na_field_missing"
    else:
        na_basis = None
    return scoring.Metrics(
        symbol=symbol, name=str(r["name"]), industry=industry, close=price,
        pb=pb_val,
        pe=float(r["pe"]) if pd.notna(r["pe"]) else None,
        turnover=float(r["turnover"]) if pd.notna(r["turnover"]) else None,
        dividend_yield=div["dividend_yield"],
        div_yoy=div["div_yoy"],
        roe_3y=roe_3y_val,
        debt_ratio=ratios["debt_ratio"],
        np_yoy=ratios["np_yoy"],
        ocf_to_np=ocf_to_np,
        fcf_cover=fcf_cover,
        payout_ratio=payout_ratio,
        price_position=pos,
        pb_percentile=pb_pct,
        div_gap_count=div["div_gap_count"],
        no_recent_dividend=div["no_recent_dividend"],
        is_bank=is_bank,
        is_insurance=is_insurance,
        cont_div_years=div.get("cont_years"),
        cont_div_first_fy=div.get("first_fy"),
        sustainable_yield=sustainable_yield,
        yield_basis=yield_basis,
        coverage_ocf=coverage_ocf,
        np_ocf_basis=na_basis,
        fcf_cover_basis=na_basis,
        div_growth_cagr=div_growth_cagr,
        div_growth_basis=div_growth_basis,
        np_growth_cagr=np_growth_cagr,
        np_growth_basis=np_growth_basis,
        np_growth_note=np_growth_note,
        ocf_to_np_3y=ocf_to_np_3y,
        pb_bonus_blocked_reason=pb_bonus_blocked_reason,
        revenue_cagr_3y=rs["cagr"],
        revenue_decline_flag=revenue_decline_flag,
        revenue_basis=revenue_basis,
        ocf_cover_div_3y=ocf_cover_div_3y,
        ocf_cover_basis=ocf_cover_basis,
        np_revenue_consistency=(
            ("revenue_declining" if np_growth_cagr > 0 and rs["cagr"] < 0
             else "ok")
            if np_growth_cagr is not None and rs["cagr"] is not None else None),
        data_date=cache.data_date(["dividend", "financial", "cashflow",
                                   "pb_hist", "kline"], symbol),
    )


def _merged_cont_years(m, web_cont: dict | None, merge: str = "min") -> tuple:
    """连续分红年数合并：双源可用取 min（保守，2026-12-03 影响面分析：出池 0 只）；
    仅单源用可得源并标 single_source（可选降权，single_source_deduct）。
    返回 (cont_years, single_source)。"""
    web = (web_cont or {}).get(str(getattr(m, "symbol", "")))
    web = int(web) if web is not None else None
    loc = m.cont_div_years
    if loc is not None and web is not None:
        return (min(int(loc), web) if merge == "min"
                else max(int(loc), web)), False
    if web is not None:
        return web, True
    if loc is not None:
        return int(loc), True
    return None, False


def _value_gate_pass(m, vg: dict, web_cont: dict | None = None) -> bool:
    """价值白马硬门槛（量化画像）：连续分红≥N年 / 可持续股息率≥X / 覆盖约束。

    连续分红年数已在 build_snapshot 经 _merged_cont_years 合并（双源取 min）。
    股息率门槛用可持续股息率（近3年分红中位数或最低/当前总市值，口径见
    yield_basis）；可持续口径不可得时回退原单年口径。
    分红率 30~70 已降为评分项；硬门槛为覆盖约束（OCF 或 FCF / 分红中位数≥1.0，
    银保豁免）。覆盖数据不足时放行交打分层。
    营收稳定性硬门槛（strategy-step7）：近N年营收CAGR<0 或 近M报告期≥K期
    营收同比下滑 → 出局；营收数据缺失（revenue_unknown）放行，不当0、不误杀。
    """
    rs = vg.get("revenue_stability", {})
    if rs.get("enabled", False):
        if m.revenue_basis != "revenue_unknown":
            # 营收数据缺失放行（宁缺勿错杀）；可得即按阈值硬卡（方案A：CAGR<-5%）
            if getattr(m, "revenue_cagr_3y", None) is not None \
                    and m.revenue_cagr_3y < float(rs.get("revenue_cagr_threshold", -5.0)):
                return False
            if getattr(m, "revenue_decline_flag", None):
                return False
    if vg.get("require_ocf_cover_div", False) and not m.is_fi:
        # 盈利质量校验（strategy-step7）：近3年OCF中位数≥分红总额中位数；
        # ocf_cover_basis=na（数据缺失）放行，不当0、不误杀
        if getattr(m, "ocf_cover_div_3y", None) is False:
            return False
    cont_min = int(vg.get("cont_div_min", 10))
    cont = m.cont_div_years
    if cont is None or cont < cont_min:
        return False
    # 可持续股息率优先；不可得回退原单年口径
    y = m.sustainable_yield
    y_min = float(vg.get("sustainable_yield_min", vg.get("yield_min", 4.0)))
    if y is None:
        y = m.dividend_yield
        y_min = float(vg.get("yield_min", 4.0))
    if y is None or y < y_min:
        return False
    # 分红率 30~70 已降为评分项（bonus.payout_ratio）；硬门槛改覆盖约束：
    # 近3年 OCF/分红中位数≥1.0 或 FCF/分红中位数≥1.0（银行/保险豁免，阶段4专用门禁）
    if not m.is_fi:
        cov_min = float(vg.get("coverage_min", 1.0))
        cov_ok = None
        if m.coverage_ocf is not None:
            cov_ok = m.coverage_ocf >= cov_min
        if cov_ok is False:
            return False
        # cov_ok None = 覆盖数据不足 → 放行交打分层（宁缺勿错杀）
    return True


def _local_cont_map() -> dict:
    """本地分红缓存的连续分红年数映射 {symbol: years}（零网络）。

    用途：盈慢网映射失效时的收缩兜底（本地 12 年窗口已回填）+
    两口径交叉核对（max(本地,网页) 有系统性偏高风险，漂移要留痕）。
    """
    out = {}
    now = pd.Timestamp.now()
    for p in (ROOT / "backend" / "cache" / "dividend").glob("*.json"):
        try:
            raw = json.loads(p.read_text())
            df = pd.DataFrame.from_records(raw.get("rows") or [])
            if df.empty:
                continue
            m = cleaner.dividend_metrics(df, 1.0, now)
            if m.get("cont_years"):
                out[p.stem] = int(m["cont_years"])
        except Exception:
            continue
    return out


def shrink_coverage_stats(cand, web_cont: dict, prev_syms: set,
                          local_cont: dict, cont_min: int = 10) -> dict:
    """收缩覆盖率统计（只读不改行为）：候选/映射命中/昨日入表补充/兜底命中/覆盖率。

    coverage = 映射命中数 ÷ 第一段候选数（复用 mapping_coverage_warn 阈值告警）。
    """
    first_syms = {str(s).zfill(6) for s in cand["symbol"]} if len(cand) else set()
    map_syms = {str(k).zfill(6) for k in web_cont}
    mapping_hits = len(first_syms & map_syms)
    return {
        "candidates": len(first_syms),
        "mapping_hits": mapping_hits,
        "prev_hits": len(first_syms & prev_syms),
        "fallback_hits": len(first_syms & {s for s, y in local_cont.items()
                                           if y >= cont_min}),
        "coverage": round(mapping_hits / len(first_syms), 4) if first_syms else 0.0,
    }


def build_snapshot(trade_day: date = None, save: bool = True) -> pd.DataFrame:
    """收盘后主流程。返回每日一表 DataFrame（按分数降序）。

    save=False 时纯内存计算（静态化 build_static.py 用），不落库不写 Redis。
    """
    KLINE_FAILS.clear()  # 12-07 留痕：每轮构建重置日K失败计数
    params = load_params(refresh=True)
    now = pd.Timestamp.now()
    spot = fetcher.fetch_spot()
    pe_source = ("腾讯TTM" if "腾讯" in str(spot.attrs.get("spot_source", ""))
                 else "东财动态" if "东财" in str(spot.attrs.get("spot_source", "")) else "")
    # 预筛：放宽阈值（来自参数）+ 行业黑名单，控制逐股拉取的候选量（两处共用）。
    cand = first_stage_candidates(spot, params)
    log.info("预筛候选 %d / %d 只", len(cand), len(spot))

    teny = fetcher.fetch_10y_yield(          # 全程只需调一次（宏观慢变量）
        params.get("display", {}).get("teny_fallback", 2.0))
    rows = []
    skipped = 0
    interval = float(params.get("fetcher", {}).get("symbol_interval", 0.3))
    vg = params.get("value_gate", {})
    cont_merge = vg.get("cont_merge", "min")            # min=双源可用取min（保守）
    single_deduct = int(vg.get("single_source_deduct", 0))  # 单源连续分红降权，默认0=只标记
    # 连续分红网页映射（盈慢网）：分红缓存窗口不足时补齐连续年数
    web_cont_path = ROOT / "backend" / "cache" / "cont_div_web.json"
    web_cont = {}
    if web_cont_path.exists():
        try:
            web_cont = json.loads(web_cont_path.read_text())
            log.info("连续分红网页映射 %d 条", len(web_cont))
        except Exception:
            web_cont = {}
    local_cont = _local_cont_map()   # 本地连续分红：收缩兜底 + 与网页映射交叉核对
    # 拉取范围收缩（方案一 2026-12-03 南哥点单）：白马硬门槛要求连续分红≥10年，
    # 盈慢网映射即该必要条件的权威名单——映射外的股票注定出局，不逐股拉取。
    # 保底并集昨日入表名单，防止映射延迟导致漏拉。
    prev_syms = set()
    try:
        prev = json.loads((ROOT / "frontend" / "public" / "data.json").read_text())
        if prev.get("status") == "ok":
            prev_syms = {str(r.get("symbol")).zfill(6) for r in prev.get("rows", [])}
    except Exception:
        pass
    if web_cont:
        # 两口径交叉核对：漂移>2年留痕（系统性偏高风险）
        drift = {}
        for s, w in web_cont.items():
            loc = local_cont.get(str(s).zfill(6))
            if loc is not None and abs(loc - int(w)) > 2:
                drift[str(s).zfill(6)] = (loc, int(w))
        if drift:
            log.warning("连续分红口径漂移 %d 只（本地 vs 盈慢网）: %s", len(drift), drift)
        # 映射覆盖率监控：第一段候选中被映射覆盖的比例，低于阈值告警（应触发抽样回捞）
        stats = shrink_coverage_stats(cand, web_cont, prev_syms, local_cont,
                                      int(vg.get("cont_div_min", 10)))
        cov_warn = float(vg.get("mapping_coverage_warn", 0.95))
        log.info("收缩覆盖率: 候选 %d | 映射命中 %d | 昨日入表补充 %d | 本地兜底命中 %d"
                 " | 覆盖率 %.1f%%",
                 stats["candidates"], stats["mapping_hits"], stats["prev_hits"],
                 stats["fallback_hits"], stats["coverage"] * 100)
        if stats["coverage"] < cov_warn:
            log.warning("映射覆盖率 %.1f%% 低于阈值 %.0f%%（应跑"
                        " scrape_cont_div_web.py --backfill 抽样回捞）",
                        stats["coverage"] * 100, cov_warn * 100)
        before = len(cand)
        allowed = {str(k).zfill(6) for k in web_cont} | prev_syms
        cand = cand[cand["symbol"].astype(str).str.zfill(6).isin(allowed)]
        log.info("拉取范围收缩（连续分红映射∪昨日入表）: %d -> %d 只", before, len(cand))
    else:
        # 盈慢网映射失效：本地分红缓存连续分红≥N年直接参与收缩（零网络兜底），
        # 不回退全量逐股拉取（必被限流）
        cont_min = int(vg.get("cont_div_min", 10))
        allowed = {s for s, y in local_cont.items() if y >= cont_min} | prev_syms
        before = len(cand)
        cand = cand[cand["symbol"].astype(str).str.zfill(6).isin(allowed)]
        log.info("盈慢网映射失效，本地连续分红≥%d年收缩: %d -> %d 只",
                 cont_min, before, len(cand))
    log.info("最终逐股拉取 %d 只", len(cand))
    for _, r in cand.iterrows():
        try:
            m = build_metrics(r, now, params)
        except Exception as e:
            log.warning("%s 计算失败: %s", r.get("symbol"), e)
            continue
        # 价值白马硬门槛（量化画像 2026-12-02）：连续分红≥N年 / 股息率≥X /
        # 分红率 30~70。不达标直接出局，不进快照不参与打分。
        # 网页映射补齐连续年数，门槛与入表显示同源。
        # 连续分红合并：双源可用取 min（保守），仅单源标 single_source
        m.cont_div_years, cont_single = _merged_cont_years(m, web_cont, cont_merge)
        if vg.get("enabled", False) and not _value_gate_pass(m, vg):
            skipped += 1
            continue
        if interval > 0:
            time.sleep(interval)   # 逐股节流，避免公开接口反爬封禁
        gates = classifier.check_gates(m, params)
        score = scoring.total_score(m, params)
        if cont_single and single_deduct:
            # 单源连续分红降权（可配置，默认 0=只标记不扣分）
            score["total"] += single_deduct
            score["detail"]["单源连续分红"] = single_deduct
        tags, alerts = classifier.build_tags(m, params)
        pool, pool_reason = classifier.classify(m, gates, params)
        advice = classifier.position_advice(pool, m.price_position, params)
        spread = round(m.dividend_yield - teny, 2) if m.dividend_yield is not None else None
        # 阶段6拍板：bonus_max 分组化——逐股实际可达 bonus_max（fcf_cover 缺失 91 / 可得 78），组内归一化分母
        if params.get("bonus_max_grouped"):
            bonus_max_group = bonus_max(params, m=m)
        else:
            bonus_max_group = bonus_max(params)
        rows.append({
            "trade_date": trade_day or date.today(), "symbol": m.symbol, "name": m.name,
            "industry": m.industry, "close": m.close, "pb": m.pb, "pe": m.pe,
            "turnover": m.turnover, "dividend_yield": m.dividend_yield, "spread": spread,
            "bonus_max_group": bonus_max_group,
            "sustainable_yield": m.sustainable_yield,
            "yield_basis": m.yield_basis or (
                "single_year_fallback" if m.dividend_yield is not None else None),
            "coverage_ocf": m.coverage_ocf,
            "np_ocf_basis": m.np_ocf_basis,
            "fcf_cover_basis": m.fcf_cover_basis,
            "coverage_basis": m.coverage_basis,
            "div_growth_cagr": m.div_growth_cagr,
            "div_growth_basis": m.div_growth_basis,
            "np_growth_cagr": m.np_growth_cagr,
            "np_growth_basis": m.np_growth_basis,
            "np_growth_note": m.np_growth_note,
            "ocf_to_np_3y": m.ocf_to_np_3y,
            "pb_bonus_blocked_reason": m.pb_bonus_blocked_reason,
            "revenue_cagr_3y": m.revenue_cagr_3y,
            "revenue_decline_flag": m.revenue_decline_flag,
            "revenue_basis": m.revenue_basis,
            "ocf_cover_div_3y": m.ocf_cover_div_3y,
            "ocf_cover_basis": m.ocf_cover_basis,
            "growth_quality_flag": m.growth_quality_flag,
            "np_revenue_consistency": m.np_revenue_consistency,
            "ocf_to_np": m.ocf_to_np,
            "price_position": m.price_position, "roe_3y": m.roe_3y,
            "data_date": m.data_date,
            "debt_ratio": m.debt_ratio, "div_yoy": m.div_yoy, "np_yoy": m.np_yoy,
            "payout_ratio": m.payout_ratio, "pb_percentile": m.pb_percentile,
            "div_gap_count": m.div_gap_count,
            "no_recent_dividend": m.no_recent_dividend,
            "cont_div_years": m.cont_div_years,
            "cont_div_single_source": cont_single,
            "fake_high_yield": any("异常高息" in t for t in tags),
            "div_anomaly": any("疑似特别分红" in t for t in tags),
            "cashflow_bad": "现金流恶化" in tags,
            "tags": json.dumps(tags, ensure_ascii=False),
            "gates": json.dumps(gates, ensure_ascii=False),
            "gate_fail_cnt": sum(1 for ok in gates.values() if not ok),
            "score_total": score["total"], "bonus_max": score["bonus_max"],
            "score_detail": json.dumps(score, ensure_ascii=False),
            "alert": json.dumps(alerts, ensure_ascii=False),
            "pool": pool, "position_advice": advice,
        })
        if alerts:
            log.warning("警报 %s %s: %s", m.symbol, m.name, alerts)

    df = pd.DataFrame(rows)
    df.attrs["pe_source"] = pe_source
    df.attrs["spot"] = spot  # 全市场快照引用（成长池海选复用，不二次拉取）
    df.attrs["kline_stale_count"] = len(KLINE_FAILS)  # 12-07 留痕：日K增量失败数
    if vg.get("enabled", False):
        log.info("价值白马硬门槛剔除 %d 只，入表 %d 只", skipped, len(df))
    if not df.empty:
        df = df.sort_values("score_total", ascending=False)
    if save:
        save_snapshot(df)
        cache_snapshot(df)
    return df


def save_snapshot(df: pd.DataFrame):
    """落库 PG/SQLite（历史快照，支撑回测）。"""
    if df.empty:
        return
    with SessionLocal() as s:
        s.query(DailySnapshot).filter(
            DailySnapshot.trade_date == df.iloc[0]["trade_date"]).delete()
        s.bulk_insert_mappings(DailySnapshot, df.to_dict("records"))
        s.commit()


def cache_snapshot(df: pd.DataFrame):
    """当日快照写入 Redis；不可用时降级直读库。"""
    if df.empty:
        return
    try:
        import redis
        from .config import REDIS_URL
        r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        r.setex(f"snapshot:{df.iloc[0]['trade_date']}", 86400 * 3,
                df.to_json(orient="records", force_ascii=False))
    except Exception as e:
        log.warning("Redis 缓存失败（降级直读库）: %s", e)
