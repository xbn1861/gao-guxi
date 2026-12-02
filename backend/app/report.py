# -*- coding: utf-8 -*-
"""每日一表输出脚本：生成 JSON 结果 + 打印控制台排版表格。

用法（在 backend 目录下）：
  python -m app.report --demo                  # 内置示例数据，离线演示规则引擎
  python -m app.report                         # 实时拉取并计算当日（需 AkShare 网络）
  python -m app.report --from-db 2025-12-01    # 回看已存历史快照
  python -m app.report --json out.json --pool 攒股池 --limit 30

前端暂缓阶段，用本脚本验证规则引擎与数据管道的正确性。
"""
import argparse
import json
import sys
from datetime import date, datetime

from .classifier import POOL_NONE, POOL_QUALITY, POOL_ZANGU, build_tags, check_gates, classify, position_advice
from .params import bonus_max, load_params
from .scoring import Metrics, total_score

# 表格列定义: (标题, 字段, 显示宽度)
COLUMNS = [
    ("#", "rank", 4), ("代码", "symbol", 8), ("名称", "name", 12),
    ("标记", "tags", 16), ("现价", "close", 7), ("PB", "pb", 6),
    ("PE", "pe", 6), ("换手%", "turnover", 7), ("股息%", "dividend_yield", 7),
    ("PB分位", "pb_percentile", 7), ("断档", "div_gap_count", 5),
    ("ROE", "roe_3y", 7), ("负债%", "debt_ratio", 7), ("分红YoY", "div_yoy", 8),
    ("得分", "score_total", 6), ("池别", "pool", 14), ("建议", "position_advice", 16),
]


def _w(s) -> int:
    """CJK 字符按 2 个显示宽度计。"""
    return sum(2 if ord(c) > 0x2E80 else 1 for c in str(s))


def _pad(s, width: int) -> str:
    s = "" if s is None else str(s)
    return s + " " * max(0, width - _w(s))


def render_table(rows: list, title: str, params: dict) -> str:
    lines = [f"📊 {title}", "═" * 120]
    header = " ".join(_pad(t, w) for t, _, w in COLUMNS)
    lines.append(header)
    lines.append("─" * 120)
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        lines.append(" ".join(_pad(r.get(k), w) for _, k, w in COLUMNS))
    lines.append("═" * 120)
    alerts = [(r["symbol"], r.get("alert") or []) for r in rows if r.get("alert")]
    if alerts:
        lines.append("🚨 警报:")
        for sym, msgs in alerts:
            for msg in msgs:
                lines.append(f"   {sym} {msg}")
    lines.append(f"参数版本 {params.get('version')} · 加分项上限 {bonus_max(params)}"
                 f" + PB分位额外 {params.get('pb_percentile', {}).get('points', 0)}")
    return "\n".join(lines)


# ---------- demo 数据：覆盖全部规则分支，离线验证规则引擎 ----------

def demo_rows(params: dict) -> list:
    """内置示例：正常入池/等回调/区域银行/异常高息/断档/现金流恶化/无分红/优质公司。"""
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
            "pool": pool, "position_advice": position_advice(pool, m.price_position, params),
            "alert": alerts, "reason": reason, "score_detail": score,
            "gates": gates,
        })
    rows.sort(key=lambda x: x["score_total"], reverse=True)
    return rows


def rows_from_db(day):
    """回看已存历史快照。

    容错：请求日期无快照（周末/节假日/当日未跑批）时，自动顺延到
    最近一个有快照的交易日。返回 (生效日期, rows)；完全无历史返回 (None, [])。
    """
    from sqlalchemy import func

    from .models import DailySnapshot, SessionLocal
    with SessionLocal() as s:
        last = s.query(func.max(DailySnapshot.trade_date)).filter(
            DailySnapshot.trade_date <= day).scalar()
        if last is None:
            return None, []
        snapshots = s.query(DailySnapshot).filter(
            DailySnapshot.trade_date <= last).order_by(
            DailySnapshot.score_total.desc()).all()
        return last, [{
            "symbol": x.symbol, "name": x.name, "industry": x.industry,
            "close": x.close, "pb": x.pb, "pe": x.pe, "turnover": x.turnover,
            "dividend_yield": x.dividend_yield, "pb_percentile": x.pb_percentile,
            "div_gap_count": x.div_gap_count, "roe_3y": x.roe_3y,
            "debt_ratio": x.debt_ratio, "div_yoy": x.div_yoy,
            "score_total": x.score_total, "tags": "/".join(x.tags or []) or "-",
            "pool": x.pool, "position_advice": x.position_advice,
            "alert": x.alert or [], "score_detail": x.score_detail,
        } for x in snapshots]


def _safe_streams():
    """输出流编码加固。

    Windows 中文系统下，管道/重定向输出默认用 GBK 编码，emoji（📊💾🚨⚠️）
    会触发 UnicodeEncodeError。管道输出统一走 UTF-8；交互式终端本身
    走 WriteConsoleW 原生 Unicode，仅需兜底替换不可编码字符。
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


def main():
    _safe_streams()
    ap = argparse.ArgumentParser(description="每日一表输出（JSON + 控制台表格）")
    ap.add_argument("--demo", action="store_true", help="内置示例数据离线演示")
    ap.add_argument("--from-db", metavar="YYYY-MM-DD", help="回看已存快照")
    ap.add_argument("--json", metavar="PATH", help="JSON 输出路径")
    ap.add_argument("--pool", help="只显示指定池别")
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()

    params = load_params(refresh=True)
    if args.demo:
        rows = demo_rows(params)
        title = "A股高股息监测 · 每日一表（DEMO 演示数据）"
        generated = datetime.now().isoformat(timespec="seconds")
    elif args.from_db:
        try:
            from .models import init_db
            init_db()  # 空库时先建表，避免 no such table 崩溃
            effective, rows = rows_from_db(args.from_db)
        except Exception as e:
            print(f"⚠️ 读取历史快照失败：{e}")
            return 1
        if effective is None:
            print(f"⚠️ 数据库中不存在 {args.from_db}（含其之前）的任何快照。"
                  f"请先运行 python -m app.report 生成每日一表。")
            return 1
        note = "" if str(effective) == str(args.from_db) \
            else f"（{args.from_db} 无快照，自动顺延至最近交易日）"
        title = f"A股高股息监测 · 历史快照 {effective}{note}"
        generated = datetime.now().isoformat(timespec="seconds")
    else:
        from .snapshot import build_snapshot
        df = build_snapshot()
        rows = df.to_dict("records")
        title = f"A股高股息监测 · 每日一表 {date.today()}"
        generated = datetime.now().isoformat(timespec="seconds")

    if args.pool:
        rows = [r for r in rows if r.get("pool") == args.pool]
    rows = rows[:args.limit]

    print(render_table(rows, title, params))
    payload = {"generated_at": generated, "params_version": params.get("version"),
               "bonus_max": bonus_max(params), "rows": rows}
    out = args.json or f"reports/snapshot_{date.today()}.json"
    import os
    os.makedirs("reports", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, default=str)
    print(f"💾 JSON 已写入 {out}（{len(rows)} 行）")


if __name__ == "__main__":
    sys.exit(main())
