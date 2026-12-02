# -*- coding: utf-8 -*-
"""将内置演示数据写入 daily_snapshots（前端联调/验证用）。

与 build_snapshot 落库格式完全一致：tags/gates/score_detail/alert 存 JSON 字符串。
真实数据请跑每日批处理或 POST /api/run 覆盖当日。
"""
import json
from datetime import date

from app.fetcher import fetch_10y_yield
from app.models import DailySnapshot, SessionLocal, init_db
from app.params import load_params
from app.report import demo_rows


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
