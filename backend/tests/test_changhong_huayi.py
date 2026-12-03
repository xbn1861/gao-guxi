# -*- coding: utf-8 -*-
"""阶段7回归用例：长虹华意(000404) 营收连续下滑被硬门槛排除（真实缓存数据）。

背景：攒股池高分股营收连续4年萎缩、当期股息率仅0.5%却通过筛选——
根因是策略无营收防线 + 可持续股息率奖励下跌股。本用例锁定修复效果。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/test_changhong_huayi.py -q
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import cleaner  # noqa: E402
from app.scoring import Metrics  # noqa: E402
from app.snapshot import _value_gate_pass  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent

VG = {"enabled": True, "cont_div_min": 10, "yield_min": 4.0,
      "sustainable_yield_min": 4.0, "require_ocf_cover_div": True,
      "revenue_stability": {"enabled": True, "revenue_cagr_years": 3,
                            "revenue_decline_periods": 4,
                            "revenue_decline_threshold": 3}}


def _load_rows(p: Path) -> pd.DataFrame:
    return pd.DataFrame.from_records(json.loads(p.read_text())["rows"])


def _metrics_from_cache() -> Metrics:
    """用长虹华意真实缓存组装 Metrics（与 build_metrics 同口径）。"""
    fin = _load_rows(ROOT / "backend" / "cache" / "financial" / "000404.json")
    cash = _load_rows(ROOT / "backend" / "cache" / "cashflow" / "000404.json")
    div_df = _load_rows(ROOT / "backend" / "cache" / "dividend" / "000404.json")
    now = pd.Timestamp.now()

    rs = cleaner.revenue_stability_stats(fin, cagr_years=3, decline_periods=4)
    decline_flag = None
    if rs["decline_count"] is not None:
        decline_flag = rs["decline_count"] >= 3
    revenue_basis = ("revenue_unknown"
                     if rs["cagr"] is None and rs["decline_count"] is None
                     else None)

    # 可持续股息率：近3年分红中位数/现价（price 用真实现价口径，见 data.json）
    sus = cleaner.div_per_share_stats(div_df, now, years=3)
    price = 6.18  # 长虹华意现价（2026-12-03 快照口径，仅影响股息率量级）
    sustainable_yield = None
    if sus.get("median") and price:
        sustainable_yield = round(sus["median"] / price * 100, 2)

    cont = cleaner.dividend_metrics(div_df, price, now).get("cont_years")
    ocf_div = cleaner.ocf_div_cover_3y(cash, div_df, years=3)
    return Metrics(
        symbol="000404", name="长虹华意", industry="", close=price,
        dividend_yield=0.5, sustainable_yield=sustainable_yield,
        yield_basis="median_3y", cont_div_years=cont, payout_ratio=50,
        revenue_cagr_3y=rs["cagr"], revenue_decline_flag=decline_flag,
        revenue_basis=revenue_basis,
        ocf_cover_div_3y=(None if ocf_div["ocf_med"] is None
                          or ocf_div["div_med"] is None
                          else ocf_div["ocf_med"] >= ocf_div["div_med"]),
        ocf_cover_basis=(None if ocf_div["ocf_med"] is not None
                         and ocf_div["div_med"] is not None else "na"),
    )


def test_changhong_huayi_revenue_gate_single_period_decline_excluded():
    # 方案A拍板（12-03，单期口径）：长虹华意 CAGR -3.46% 虽属小幅波动，
    # 但近4期下滑4期且单期幅度-13.05%>5% → 仍出局（深度波动不放行）
    m = _metrics_from_cache()
    assert m.revenue_cagr_3y is not None and -5.0 <= m.revenue_cagr_3y < 0
    assert m.revenue_decline_flag is True
    # 硬门槛排除：出局，不进打分
    assert not _value_gate_pass(m, dict(VG))


def test_changhong_huayi_growth_consistency_flag():
    # 即便进入打分，减收增利也会被成长项减半标记（双保险断言）
    m = _metrics_from_cache()
    m.np_growth_cagr = 5.0  # 假设净利为正（减收增利场景）
    from app.scoring import growth_consistency_flag
    assert growth_consistency_flag(m, {"growth_consistency": {"enabled": True}}) \
        == "revenue_declining"


def test_changhong_huayi_sustainable_yield_not_inflated():
    # 旧策略漏洞实证：单年股息率 5.34%、可持续股息率（3年中位口径）4.85%
    # ≥4% 门槛——中位口径下它本身过门槛；方案A后由营收门槛（单期-13.05%>5%）兜底出局
    m = _metrics_from_cache()
    m.np_growth_cagr = 23.49  # 净利CAGR（缓存可算）
    assert m.sustainable_yield is not None and m.sustainable_yield >= 4.0
    # 减收增利标记仍生效（净利CAGR 23.49 vs 营收CAGR -3.46）
    from app.scoring import growth_consistency_flag
    assert growth_consistency_flag(m, {"growth_consistency": {"enabled": True}}) \
        == "revenue_declining"
