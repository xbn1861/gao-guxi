# -*- coding: utf-8 -*-
"""本地预览脚本：只用已缓存数据出快照，写 frontend/dist/data.json 给本地页面看。

不碰 frontend/public/data.json（git 仓库保持演示数据），不提交。
未缓存的候选直接跳过（不发起逐股拉取），行情快照与 10Y 国债各 1 次实时请求。
"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from build_static import row_to_dict  # noqa: E402
import app.cache as cache  # noqa: E402
import app.fetcher as fetcher  # noqa: E402
from app.snapshot import build_snapshot  # noqa: E402

CACHE = ROOT / "backend" / "cache" / "kline"


def _read_cache_df(kind: str, symbol: str):
    """纯本地读缓存文件，不发起任何网络请求。"""
    import pandas as pd
    path = cache.CACHE_DIR / kind / f"{symbol}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not raw.get("rows"):
        return None
    import pandas as pd
    return pd.DataFrame.from_records(raw["rows"])


def _pure_get_df(kind, symbol, fetch_fn, ttl_days=None, **kw):
    return _read_cache_df(kind, symbol)


def _pure_get_df_incremental(kind, symbol, fetch_fn, date_col, max_stale_days=30):
    return _read_cache_df(kind, symbol)


# 纯缓存模式：预览期间逐股数据只读本地，避免与后台填充抢数据源
cache.get_df = _pure_get_df
cache.get_df_incremental = _pure_get_df_incremental


def inject_bank_sample(rows: list, params: dict) -> list:
    """注入一行银保验证样本（净现比缺失 → 分组分母 78 分支，剔25）。

    preview live 行业字段恢复前，78 分支在 preview 中零覆盖；本开关强制
    生成一行标记为「银保分母验证(注入)」的样本行，复用首行 schema。
    FCF不评分后（阶段6最终拍板），78 分支=净现比缺失剔除 25 分。
    """
    if not rows:
        return rows
    from app.params import bonus_max
    from app.scoring import Metrics, total_score
    m = Metrics(symbol="BANK001", name="银保分母验证(注入)", industry="银行",
                is_bank=True, close=5.0, pb=0.6, dividend_yield=6.5,
                cont_div_years=12, sustainable_yield=5.0, yield_basis="median_3y",
                coverage_ocf=1.2, coverage_fcf=0.8, roe_3y=11.5, div_yoy=8,
                payout_ratio=30, pb_percentile=0.08, price_position=35,
                np_yoy=2, is_csoe=True)
    sc = total_score(m, params)
    bmax_group = (bonus_max(params, m=m) if params.get("bonus_max_grouped")
                  else bonus_max(params))
    sample = dict(rows[0])
    sample.update({
        "symbol": m.symbol, "name": m.name, "industry": m.industry,
        "score_total": sc["total"], "bonus_max_group": bmax_group,
        "industry_unknown": False, "possible_bank_insurance": False,
    })
    rows.append(sample)
    return rows


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="本地预览（纯缓存）")
    ap.add_argument("--inject-bank-sample", action="store_true",
                    help="注入一行银保验证样本，覆盖 bonus_max_group=78 分支")
    args = ap.parse_args()
    # 已缓存白名单：五类缓存以 kline 为准
    cached = {p.stem for p in CACHE.glob("*.json")}
    print(f"已缓存 {len(cached)} 只，预览仅出这批")

    # monkey-patch：行情快照过滤到已缓存标的 → 逐股全部走缓存，不发新拉取
    orig_fetch_spot = fetcher.fetch_spot
    spot = orig_fetch_spot()
    filtered = spot[spot["symbol"].isin(cached)].copy()
    fetcher.fetch_spot = lambda: filtered

    df = build_snapshot(save=False)

    # 10Y 国债复用 build_snapshot 内部已拉取的逻辑代价高，这里直接读参数兜底值不可靠，
    # 改回实时拉一次（单请求）
    from app.fetcher import fetch_10y_yield  # noqa: E402
    from app.params import bonus_max, load_params
    params = load_params(refresh=False)
    teny = fetch_10y_yield(params.get("display", {}).get("teny_fallback", 2.0))

    preview_rows = [row_to_dict(r) for r in df.to_dict("records")]
    if args.inject_bank_sample:
        preview_rows = inject_bank_sample(preview_rows, params)
    data = {
        "status": "ok",
        "date": str(date.today()),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": "preview",
        "teny_yield": teny,
        "params_version": params.get("version"),
        "bonus_max": bonus_max(params),
        "industry_unknown_count": sum(1 for row in preview_rows if row["industry_unknown"]),
        "rows": preview_rows,
    }

    out = ROOT / "frontend" / "dist" / "data.json"
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"✅ 预览数据已写 {out}（{len(data['rows'])} 行）")


if __name__ == "__main__":
    main()
