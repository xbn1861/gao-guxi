# -*- coding: utf-8 -*-
"""一键静态化主脚本：实时拉取 → 打分 → frontend/public/data.json。

纯静态架构：无数据库、无 Redis、无 API 服务、无人工复核。
用法：
    python build_static.py          # 实时拉取并计算当日
    python build_static.py --demo   # 内置演示数据（离线，验证页面用）

容错：拉取/计算失败时输出 {"status": "error", ...} 且正常退出（退出码 0），
不崩溃，让 GitHub Actions 的提交步骤照常执行。
"""
import argparse
import json
import logging
import math
import socket
import sys
from datetime import date, datetime
from pathlib import Path

# 全局 socket 超时：baostock/东财等连接挂起时最多等 2 分钟自动断开，
# 走缓存兜底（曾经实测 baostock 挂起无超时导致整个 build 干等不停）
socket.setdefaulttimeout(120)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "frontend" / "public" / "data.json"
sys.path.insert(0, str(ROOT / "backend"))

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _safe_streams():
    """Windows 中文系统下管道输出默认 GBK，emoji（✅📊）会 UnicodeEncodeError。

    管道输出统一走 UTF-8；交互式终端走 WriteConsoleW 原生 Unicode，仅需兜底替换。
    """
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                if s.isatty():
                    s.reconfigure(errors="replace")
                else:
                    s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _clean(v, default=None):
    """numpy 标量/NaN → JSON 安全的 Python 原生值。"""
    if v is None:
        return default
    if isinstance(v, float) and math.isnan(v):
        return default
    if isinstance(v, bool):
        return v
    if hasattr(v, "item"):          # numpy scalar → python scalar
        v = v.item()
        if isinstance(v, float) and math.isnan(v):
            return default
    return v


def _json_field(v, default):
    """DB 格式的 JSON 字符串 → 原生结构；已是原生则原样（清洗后）返回。"""
    if isinstance(v, str) and v:
        try:
            return json.loads(v)
        except Exception:
            return default
    if v is None:
        return default
    return v


def _clean_deep(v):
    """递归清洗：numpy 标量/NaN → JSON 安全原生值（成长池嵌套结构用）。"""
    if isinstance(v, dict):
        return {k: _clean_deep(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean_deep(x) for x in v]
    return _clean(v)


def apply_truncate(raw: list, cap: int) -> tuple:
    """「80只」截断规则：硬门槛达标数 > cap 时按综合分（须已排序）取前 cap 并标记。

    不足 cap 不凑数；final_list 由全部门槛自然决定，cap 不反向凑满。
    返回 (final_rows, hard_gate_pass_count, truncated)。
    """
    hard = len(raw)
    if hard > cap:
        for r in raw[cap:]:
            r["truncated"] = True
        return raw[:cap], hard, True
    return raw, hard, False


def row_to_dict(r: dict) -> dict:
    """DataFrame 一行 → data.json 的干净明细（原生类型，无 JSON 字符串）。"""
    return {
        "symbol": _clean(r.get("symbol")),
        "name": _clean(r.get("name")),
        "industry": _clean(r.get("industry")),
        "industry_unknown": (industry := (_clean(r.get("industry")) or "")) == "",
        "possible_bank_insurance": industry == "" and any(
            k in str(_clean(r.get("name")) or "")
            for k in ("银行", "保险", "货币金融服务", "人寿", "财险", "养老", "健康险")),
        "data_date": _clean(r.get("data_date")),
        "close": _clean(r.get("close")),
        "pb": _clean(r.get("pb")),
        "pe": _clean(r.get("pe")),
        "turnover": _clean(r.get("turnover")),
        "dividend_yield": _clean(r.get("dividend_yield")),
        "spread": _clean(r.get("spread")),
        "sustainable_yield": _clean(r.get("sustainable_yield")),
        "yield_basis": _clean(r.get("yield_basis")),
        "coverage_ocf": _clean(r.get("coverage_ocf")),
        "coverage_fcf": _clean(r.get("coverage_fcf")),
        "div_growth_cagr": _clean(r.get("div_growth_cagr")),
        "div_growth_basis": _clean(r.get("div_growth_basis")),
        "np_growth_cagr": _clean(r.get("np_growth_cagr")),
        "np_growth_basis": _clean(r.get("np_growth_basis")),
        "np_growth_note": _clean(r.get("np_growth_note")),
        "ocf_to_np_3y": _clean(r.get("ocf_to_np_3y")),
        "bonus_max_group": _clean(r.get("bonus_max_group")),
        "np_ocf_basis": _clean(r.get("np_ocf_basis")),
        "fcf_cover_basis": _clean(r.get("fcf_cover_basis")),
        "coverage_basis": _clean(r.get("coverage_basis")),
        "pb_bonus_blocked_reason": _clean(r.get("pb_bonus_blocked_reason")),
        "revenue_cagr_3y": _clean(r.get("revenue_cagr_3y")),
        "revenue_decline_flag": _clean(r.get("revenue_decline_flag")),
        "revenue_basis": _clean(r.get("revenue_basis")),
        "ocf_cover_div_3y": _clean(r.get("ocf_cover_div_3y")),
        "ocf_cover_basis": _clean(r.get("ocf_cover_basis")),
        "growth_quality_flag": _clean(r.get("growth_quality_flag")),
        "np_revenue_consistency": _clean(r.get("np_revenue_consistency")),
        "div_anomaly": bool(_clean(r.get("div_anomaly"), False)),
        "ocf_to_np": _clean(r.get("ocf_to_np")),
        "price_position": _clean(r.get("price_position")),
        "roe_3y": _clean(r.get("roe_3y")),
        "debt_ratio": _clean(r.get("debt_ratio")),
        "div_yoy": _clean(r.get("div_yoy")),
        "np_yoy": _clean(r.get("np_yoy")),
        "payout_ratio": _clean(r.get("payout_ratio")),
        "pb_percentile": _clean(r.get("pb_percentile")),
        "div_gap_count": _clean(r.get("div_gap_count")),
        "no_recent_dividend": bool(_clean(r.get("no_recent_dividend"), False)),
        "cont_div_years": _clean(r.get("cont_div_years")),
        "cont_div_single_source": bool(_clean(r.get("cont_div_single_source"), False)),
        "fake_high_yield": bool(_clean(r.get("fake_high_yield"), False)),
        "cashflow_bad": bool(_clean(r.get("cashflow_bad"), False)),
        "tags": _json_field(r.get("tags"), []),
        "gates": _json_field(r.get("gates"), {}),
        "gate_fail_cnt": _clean(r.get("gate_fail_cnt")),
        "score_total": _clean(r.get("score_total")),
        "score_detail": _json_field(r.get("score_detail"), None),
        "pool": _clean(r.get("pool")),
        "truncated": bool(_clean(r.get("truncated"), False)),
        "rank_in_group": _clean(r.get("rank_in_group")),
        "rank_basis": _clean(r.get("rank_basis")),
        "position_advice": _clean(r.get("position_advice")),
        "alert": _json_field(r.get("alert"), []),
    }


def export_json(data: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    _safe_streams()
    ap = argparse.ArgumentParser(description="生成静态 data.json")
    ap.add_argument("--demo", action="store_true", help="内置演示数据（离线）")
    args = ap.parse_args()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        from app.classifier import rank_groups
        from app.params import bonus_max, load_params
        from app.snapshot import build_snapshot

        params = load_params(refresh=True)
        if args.demo:
            # demo 模式：完全离线，10Y 国债收益率用兜底值，不发起任何网络请求
            from seed_demo import demo_snapshot_rows
            teny = float(params.get("display", {}).get("teny_fallback", 2.0))
            raw = demo_snapshot_rows(params, teny)
            raw.sort(key=lambda x: x["score_total"], reverse=True)
            pe_source, source_mixed = "", False
            growth_data = None  # demo 离线，无成长池
            quality_data = None  # demo 离线，无质量白马池
        else:
            from app.fetcher import fetch_10y_yield
            teny = fetch_10y_yield(params.get("display", {}).get("teny_fallback", 2.0))
            snap_df = build_snapshot(save=False)
            raw = snap_df.to_dict("records")
            pe_source = str(snap_df.attrs.get("pe_source", ""))
            # PE 口径标记：东财=动态PE/腾讯=TTM；与上次快照源不同即标 source_mixed
            prev_pe_source = None
            try:
                prev_json = json.loads(OUT.read_text(encoding="utf-8"))
                prev_pe_source = prev_json.get("pe_source")
            except Exception:
                pass
            source_mixed = bool(prev_pe_source and pe_source
                                and prev_pe_source != pe_source)
            # 成长池（高股息+成长性，独立筛选/排名，不与收息池混算）+
            # 质量白马池（ROE+盈利质量）：首跑出池 → 候选缓存增量填充（TTL，~20只限流友好）→ 重筛
            growth_data, quality_data = None, None
            try:
                from app.growth import build_growth_pool
                from app.quality import build_quality_pool
                spot_df = snap_df.attrs.get("spot")
                gp = build_growth_pool(spot_df, params, None, None)
                qp = build_quality_pool(spot_df, params)
                # 候选缓存增量填充：入池+待补+差点达标 ~20只，财务/分红为季度数据 TTL 5 天
                cand_syms = sorted({r["symbol"] for pool in (gp, qp) if pool
                                    for r in pool.get("passed", []) + pool.get("near_miss", [])
                                    + pool.get("pending_div", [])})
                if cand_syms:
                    import random
                    import time as _time
                    from app import cache as _cache
                    from app.fetcher import fetch_dividend, fetch_financial
                    logging.info("三池候选缓存增量填充 %d 只", len(cand_syms))
                    miss = 0
                    for sym in cand_syms:
                        try:
                            _cache.get_df("financial", sym,
                                          lambda s=sym: fetch_financial(s)[0], 5)
                            _cache.get_df("dividend", sym,
                                          lambda s=sym: fetch_dividend(s)[0], 5)
                            miss = 0
                        except Exception as e:
                            miss += 1
                            logging.warning("候选缓存增量[%s] 失败: %s", sym, e)
                            if miss >= 3:
                                logging.warning("连续 3 次失败 → 失败即停，剩余候选明日再补")
                                break
                        _time.sleep(random.uniform(1.0, 2.0))
                    gp = build_growth_pool(spot_df, params, None, None)
                    qp = build_quality_pool(spot_df, params)
                growth_data = _clean_deep(gp)
                quality_data = _clean_deep(qp)
                logging.info("成长池 %d 只（海选 %d）· 质量白马池 %d 只（海选 %d）",
                             len(gp["passed"]), gp["candidates"],
                             len(qp["passed"]), qp["candidates"])
            except Exception as e:
                logging.warning("成长/质量池生成失败: %s", e)
                growth_data, quality_data = None, None

        # 「80只」三口径：hard_gate_pass=***；
        # truncate_cap=分数截断上限；final_list=最终入表数（截断后自然浮动不凑数）
        cap = int(params.get("truncate_cap", 80))
        raw, hard_gate_pass_count, truncated = apply_truncate(raw, cap)
        final_list_count = len(raw)
        # 分组排名框架：行业可得时按银行/保险/其他分组归一化，缺失回退全体
        raw = rank_groups(raw, params)
        if truncated:
            logging.warning("硬门槛达标 %d 只超过截断上限 %d，按综合分取前 %d",
                            hard_gate_pass_count, cap, cap)

        data_rows = [row_to_dict(r) for r in raw]
        data = {
            "status": "ok",
            "date": str(date.today()),
            "generated_at": now_str,
            "source": "demo" if args.demo else "live",
            "teny_yield": teny,
            "params_version": params.get("version"),
            "pe_source": pe_source,
            "source_mixed": source_mixed,
            "bonus_max": bonus_max(params),
            "hard_gate_pass_count": hard_gate_pass_count,
            "final_list_count": final_list_count,
            "industry_unknown_count": sum(1 for row in data_rows if row["industry_unknown"]),
            "kline_stale_count": snap_df.attrs.get("kline_stale_count", 0),
            "growth": growth_data,
            "quality": quality_data,
            "rows": data_rows,
        }
        logging.info("共 %d 行候选", len(data["rows"]))
    except Exception as e:  # 容错：不崩溃
        logging.error("生成失败: %s", e)
        # 限流/接口故障兜底：仓库已有完好 data.json 时原样保留，页面继续展示既有数据
        if OUT.exists():
            try:
                prev = json.loads(OUT.read_text(encoding="utf-8"))
                if prev.get("status") == "ok" and prev.get("rows"):
                    logging.warning("接口失败，保留仓库既有 data.json（%d 行）供页面展示",
                                    len(prev["rows"]))
                    print(f"✅ 接口失败，保留仓库既有 data.json（{len(prev['rows'])} 行）")
                    return
            except Exception:
                pass
        data = {
            "status": "error",
            "date": str(date.today()),
            "generated_at": now_str,
            "error": f"{type(e).__name__}: {e}",
            "rows": [],
        }
        logging.error("生成失败: %s", data["error"])

    export_json(data)
    print(f"✅ 已生成 {OUT}（status={data['status']}, {len(data['rows'])} 行）")


if __name__ == "__main__":
    main()
