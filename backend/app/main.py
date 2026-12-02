# -*- coding: utf-8 -*-
"""FastAPI 服务层：每日一表、个股详情、参数元信息、手动触发。

策略元信息（门槛/权重/黑名单）全部来自 strategy_params.json。
"""
import json
from datetime import date as date_cls
from typing import Optional

from fastapi import FastAPI, Query
from sqlalchemy import func, select

from .fetcher import fetch_10y_yield, load_static_list
from .models import DailySnapshot, SessionLocal, init_db
from .params import bonus_max, load_params

app = FastAPI(title="A股高股息监测", version="2.1.0")


@app.on_event("startup")
def startup():
    init_db()


@app.get("/api/snapshot")
def get_snapshot(date: date_cls = None, pool: str = None,
                 limit: int = Query(200, le=1000)):
    """每日一表。优先读 Redis，miss 回源 PG。攒股池在前按分数降序。

    容错与 --from-db 一致：请求日期无快照（周末/节假日/当日未跑批）时，
    自动回溯到最近一个有快照的交易日，返回 effective_date 供前端标注。
    """
    day = date or date_cls.today()
    effective = _latest_available_date(day)
    if effective is None:
        return {"date": str(day), "effective_date": None, "source": "db",
                "rows": [], "note": "数据库中不存在该日期（含其之前）的任何快照"}
    if effective != day:
        day = effective  # 自动回溯到最近交易日
    note = None if effective == date or date is None else \
        f"{date} 无快照，已回溯至最近交易日"

    try:  # Redis 快路径（redis 未安装/未启动时静默回源 db）
        import redis
        from .config import REDIS_URL

        r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        cached = r.get(f"snapshot:{day}")
        if cached:
            rows = json.loads(cached)
            if pool:
                rows = [x for x in rows if x.get("pool") == pool]
            return {"date": str(date or day), "effective_date": str(day),
                    "source": "redis", "rows": rows[:limit], "note": note}
    except Exception:
        pass

    with SessionLocal() as s:  # 回源数据库
        stmt = select(DailySnapshot).where(DailySnapshot.trade_date == day)
        if pool:
            stmt = stmt.where(DailySnapshot.pool == pool)
        stmt = stmt.order_by(DailySnapshot.score_total.desc()).limit(limit)
        rows = [_row(x) for x in s.scalars(stmt)]
    return {"date": str(date or day), "effective_date": str(day),
            "source": "db", "rows": rows, "note": note}


def _latest_available_date(day: date_cls) -> Optional[date_cls]:
    """请求日期（含）之前最近的有快照的交易日；完全无历史返回 None。"""
    with SessionLocal() as s:
        last = s.query(func.max(DailySnapshot.trade_date)).filter(
            DailySnapshot.trade_date <= day).scalar()
        return last


def _row(x: DailySnapshot) -> dict:
    return {
        "symbol": x.symbol, "name": x.name, "industry": x.industry,
        "close": x.close, "pb": x.pb, "pe": x.pe, "turnover": x.turnover,
        "dividend_yield": x.dividend_yield, "spread": x.spread,
        "price_position": x.price_position, "roe_3y": x.roe_3y,
        "debt_ratio": x.debt_ratio, "div_yoy": x.div_yoy, "np_yoy": x.np_yoy,
        "payout_ratio": x.payout_ratio,
        "pb_percentile": x.pb_percentile, "div_gap_count": x.div_gap_count,
        "no_recent_dividend": x.no_recent_dividend,
        "fake_high_yield": x.fake_high_yield, "cashflow_bad": x.cashflow_bad,
        "tags": x.tags, "gates": x.gates, "gate_fail_cnt": x.gate_fail_cnt,
        "score_total": x.score_total,
        "score_detail": x.score_detail, "pool": x.pool,
        "position_advice": x.position_advice,
        "alert": x.alert,
    }


@app.get("/api/dates")
def snapshot_dates(limit: int = Query(60, le=365)):
    """已有快照的交易日列表（倒序），供前端日期切换器。"""
    with SessionLocal() as s:
        days = s.query(DailySnapshot.trade_date).distinct().order_by(
            DailySnapshot.trade_date.desc()).limit(limit).all()
        return {"dates": [str(d[0]) for d in days]}


@app.get("/api/meta")
def meta():
    """前端渲染所需元信息：门槛、权重、黑名单、静态名单、10Y国债收益率。"""
    params = load_params(refresh=True)
    return {
        "params_version": params.get("version"),
        "gates": params.get("gates"),
        "bonus_max": bonus_max(params),
        "pb_percentile_bonus": params.get("pb_percentile", {}).get("points", 0),
        "deductions": params.get("deductions"),
        "industry_blacklist": sorted(params.get("vetoes", {}).get("industry_blacklist", [])),
        "central_soe": sorted(load_static_list("central_soe.csv")),
        "regional_bank": sorted(load_static_list("regional_bank.csv")),
        "teny_yield": fetch_10y_yield(params.get("display", {}).get("teny_fallback", 2.0)),
        "position": params.get("position"),
    }


@app.post("/api/run")
def run_once():
    """手动触发每日计算（调试/补数用）。"""
    from .snapshot import build_snapshot
    df = build_snapshot()
    return {"rows": len(df)}


@app.get("/api/stocks/{symbol}")
def stock_detail(symbol: str):
    """个股历史快照走势（回看）。"""
    with SessionLocal() as s:
        stmt = (select(DailySnapshot)
                .where(DailySnapshot.symbol == symbol)
                .order_by(DailySnapshot.trade_date.desc()).limit(30))
        return {"symbol": symbol, "history": [_row(x) for x in s.scalars(stmt)]}
