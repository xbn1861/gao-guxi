# -*- coding: utf-8 -*-
"""将内置演示数据写入 daily_snapshots（前端联调/验证用）。

与 build_snapshot 落库格式完全一致：tags/gates/score_detail/alert 存 JSON 字符串。
真实数据请跑每日批处理或 POST /api/run 覆盖当日。
"""
import json
from datetime import date

from app.classifier import build_tags, check_gates, classify, position_advice
from app.fetcher import fetch_10y_yield
from app.models import DailySnapshot, SessionLocal, init_db
from app.params import bonus_max, load_params
from app.scoring import Metrics, total_score


def demo_rows(params: dict) -> list:
    """内置示例：正常入池/等回调/区域银行/异常高息/断档/现金流恶化/无分红/优质公司。

    app.report.py 随旧后端栈删除（477b7f1）后内联到本文件，修复 demo 模式 ModuleNotFoundError。
    """
    base = dict(np_yoy=5.0)
    metrics = [
        Metrics(symbol="601398", name="工商银行", industry="银行", close=5.42,
                pb=0.62, pe=5.8, turnover=0.18, dividend_yield=6.42, div_yoy=8.0,
                payout_ratio=30, roe_3y=11.8, debt_ratio=92.3, ocf_to_np=0.95,
                price_position=35, pb_percentile=0.08, is_bank=True, is_csoe=True, **base),
        Metrics(symbol="601088", name="中国神华", industry="煤炭开采加工", close=38.1,
                pb=0.88, pe=9.2, turnover=0.55, dividend_yield=5.7, div_yoy=-2.0,
                payout_ratio=55, roe_3y=13.2, debt_ratio=24.1, ocf_to_np=1.1,
                price_position=92, **base),
        Metrics(symbol="600919", name="江苏银行", industry="银行", close=7.85,
                pb=0.71, pe=4.6, turnover=0.31, dividend_yield=6.11, div_yoy=5.2,
                payout_ratio=30, roe_3y=12.5, debt_ratio=91.7, ocf_to_np=1.2,
                price_position=48, is_bank=True, is_regional_bank=True, **base),
        Metrics(symbol="600999", name="假高息示范", industry="综合", close=3.2,
                pb=0.9, pe=None, turnover=0.8, dividend_yield=18.2, div_yoy=None,
                payout_ratio=None, roe_3y=None, debt_ratio=60, ocf_to_np=None,
                price_position=None, **base),
        Metrics(symbol="000001", name="断档示范", industry="电力", close=6.5,
                pb=0.8, pe=10, turnover=0.4, dividend_yield=5.2, div_yoy=3.0,
                payout_ratio=45, roe_3y=10.5, debt_ratio=60, ocf_to_np=0.9,
                price_position=30, div_gap_count=1, **base),
        Metrics(symbol="000002", name="现金流恶化示范", industry="电力", close=4.1,
                pb=0.7, pe=8, turnover=0.5, dividend_yield=5.5, div_yoy=10.0,
                payout_ratio=60, roe_3y=9.5, debt_ratio=65, ocf_to_np=0.55,
                price_position=25, **base),
        Metrics(symbol="000003", name="无分红示范", industry="造纸", close=2.0,
                pb=0.5, pe=20, turnover=0.3, dividend_yield=None, div_yoy=None,
                payout_ratio=None, roe_3y=3, debt_ratio=50,
                price_position=50, div_gap_count=3, no_recent_dividend=True, **base),
        Metrics(symbol="000004", name="优质等好价", industry="医药制造", close=15.0,
                pb=1.4, pe=20, turnover=0.9, dividend_yield=2.5, div_yoy=15.0,
                payout_ratio=40, roe_3y=16, debt_ratio=30, ocf_to_np=1.0,
                price_position=10, **base),
    ]
    rows = []
    for m in metrics:
        gates = check_gates(m, params)
        score = total_score(m, params)
        # 与 build_snapshot 一致：bonus_max_grouped 开启时按逐股分母
        bmax_group = (bonus_max(params, m=m) if params.get("bonus_max_grouped")
                      else bonus_max(params))
        tags, alerts = build_tags(m, params)
        pool, reason = classify(m, gates, params)
        rows.append({
            "symbol": m.symbol, "name": m.name, "industry": m.industry,
            "close": m.close, "pb": m.pb, "pe": m.pe, "turnover": m.turnover,
            "dividend_yield": m.dividend_yield,
            "pb_percentile": m.pb_percentile, "div_gap_count": m.div_gap_count,
            "roe_3y": m.roe_3y, "debt_ratio": m.debt_ratio, "div_yoy": m.div_yoy,
            "price_position": m.price_position, "payout_ratio": m.payout_ratio,
            "ocf_to_np": m.ocf_to_np, "no_recent_dividend": m.no_recent_dividend,
            "score_total": score["total"], "tags": "/".join(tags) or "-",
            "bonus_max_group": bmax_group,
            "pool": pool, "position_advice": position_advice(pool, m.price_position, params),
            "alert": alerts, "reason": reason, "score_detail": score,
            "gates": gates,
        })
    rows.sort(key=lambda x: x["score_total"], reverse=True)
    return rows


def demo_snapshot_rows(params: dict, teny: float) -> list:
    """演示数据 → 与 build_snapshot 落库一致的行 dict 列表（未写库）。"""
    rows = []
    for r in demo_rows(params):
        tags = [] if r["tags"] == "-" else r["tags"].split("/")
        rows.append({
            "trade_date": date.today(),
            "symbol": r["symbol"], "name": r["name"], "industry": r["industry"],
            "close": r["close"], "pb": r["pb"], "pe": r["pe"],
            "turnover": r["turnover"], "dividend_yield": r["dividend_yield"],
            "spread": round(r["dividend_yield"] - teny, 2)
                      if r["dividend_yield"] is not None else None,
            "price_position": r["price_position"], "roe_3y": r["roe_3y"],
            "debt_ratio": r["debt_ratio"], "div_yoy": r["div_yoy"],
            "payout_ratio": r["payout_ratio"], "pb_percentile": r["pb_percentile"],
            "div_gap_count": r["div_gap_count"],
            "no_recent_dividend": r["no_recent_dividend"],
            "fake_high_yield": any("异常高息" in t for t in tags),
            "cashflow_bad": any("现金流恶化" in t for t in tags),
            "tags": json.dumps(tags, ensure_ascii=False),
            "gates": json.dumps(r["gates"], ensure_ascii=False),
            "gate_fail_cnt": sum(1 for ok in r["gates"].values() if not ok),
            "score_total": r["score_total"],
            "bonus_max": r["score_detail"].get("bonus_max", 105),
            "bonus_max_group": r["bonus_max_group"],
            "score_detail": json.dumps(r["score_detail"], ensure_ascii=False),
            "alert": json.dumps(r["alert"], ensure_ascii=False),
            "pool": r["pool"], "position_advice": r["position_advice"],
        })
    return rows


def main():
    init_db()
    params = load_params(refresh=True)
    teny = fetch_10y_yield(params.get("display", {}).get("teny_fallback", 2.0))
    rows = demo_snapshot_rows(params, teny)

    with SessionLocal() as s:
        s.query(DailySnapshot).filter(DailySnapshot.trade_date == date.today()).delete()
        s.bulk_insert_mappings(DailySnapshot, rows)
        s.commit()
    print(f"seeded {len(rows)} demo rows for {date.today()}")


if __name__ == "__main__":
    main()
