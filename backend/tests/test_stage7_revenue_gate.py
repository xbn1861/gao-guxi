# -*- coding: utf-8 -*-
"""阶段7营收稳定性硬门槛回归测试：减收增利企业不得系统性放行。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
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
                            "revenue_decline_threshold": 3,
                            "revenue_cagr_threshold": -5.0,
                            "revenue_decline_pct": 5.0}}


def _m(**kw) -> Metrics:
    m = Metrics(symbol="000000", name="测试", industry="", close=10.0,
                dividend_yield=5.0, sustainable_yield=5.0,
                yield_basis="median_3y", cont_div_years=12, payout_ratio=50)
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def test_revenue_cagr_deep_decline_excluded():
    # 方案A：CAGR < -5% 才出局
    m = _m(revenue_cagr_3y=-6.0, revenue_decline_flag=None)
    assert not _value_gate_pass(m, dict(VG))


def test_revenue_cagr_small_decline_passes():
    # 方案A：小幅下滑（CAGR -3%）放行，不再一刀切误杀
    m = _m(revenue_cagr_3y=-3.0, revenue_decline_flag=False)
    assert _value_gate_pass(m, dict(VG))


def test_revenue_decline_flag_excluded():
    # 近4报告期≥3期下滑且单期幅度>5% → 出局
    m = _m(revenue_cagr_3y=2.0, revenue_decline_flag=True)
    assert not _value_gate_pass(m, dict(VG))


def test_revenue_decline_small_amp_passes():
    # 3期下滑但幅度≤5%（正常经营波动）→ 放行
    m = _m(revenue_cagr_3y=2.0, revenue_decline_flag=False)
    assert _value_gate_pass(m, dict(VG))


def test_revenue_unknown_passes():
    # 营收数据缺失 → 标 revenue_unknown 放行（不当0、不误杀）
    m = _m(revenue_cagr_3y=None, revenue_decline_flag=None,
           revenue_basis="revenue_unknown")
    assert _value_gate_pass(m, dict(VG))


def test_revenue_healthy_passes():
    m = _m(revenue_cagr_3y=3.0, revenue_decline_flag=False)
    assert _value_gate_pass(m, dict(VG))


def test_gate_disabled_keeps_old_behavior():
    vg = dict(VG)
    vg["revenue_stability"] = {"enabled": False}
    m = _m(revenue_cagr_3y=-10.0, revenue_decline_flag=True)
    assert _value_gate_pass(m, vg)


def _load_rows(p: Path) -> pd.DataFrame:
    import json
    return pd.DataFrame.from_records(json.loads(p.read_text())["rows"])


def test_revenue_stability_stats_real_cache_changhong_huayi():
    # 真实缓存回归：长虹华意(000404) CAGR小幅下滑但单期-13.05%>5% → 仍出局
    p = ROOT / "backend" / "cache" / "financial" / "000404.json"
    if not p.exists():
        return  # 缓存文件缺失时跳过（回归用例在 test_changhong_huayi 中硬断言）
    fin = _load_rows(p)
    s = cleaner.revenue_stability_stats(fin, cagr_years=3, decline_periods=4)
    assert s["cagr"] is not None and -5.0 <= s["cagr"] < 0
    assert s["decline_count"] is not None and s["decline_count"] >= 3
    # 单期幅度>5% → 触发门槛（拍板口径：近4期≥3期下滑且单期幅度>5%）
    assert s["max_decline"] is not None and s["max_decline"] > 5.0


def test_revenue_stability_stats_empty():
    s = cleaner.revenue_stability_stats(None)
    assert s == {"cagr": None, "decline_count": None, "max_decline": None}


def test_revenue_stability_stats_insufficient_window():
    # 年报跨度不足（只有2个年度值）→ CAGR 不算，不下结论
    rows = [{"报告期": f"{y}-12-31", "营业总收入": 100.0}
            for y in (2024, 2025)]
    s = cleaner.revenue_stability_stats(pd.DataFrame(rows))
    assert s["cagr"] is None
    assert s["decline_count"] is None  # 无同比增长率列 → None


def test_revenue_stability_stats_decline_window_incomplete():
    # 同比增长率仅2期可得 → 下滑期数不下结论
    rows = [{"报告期": f"{y}-12-31", "营业总收入": 100.0,
             "营业总收入同比增长率": v}
            for y, v in ((2022, -5.0), (2023, -5.0))]
    s = cleaner.revenue_stability_stats(pd.DataFrame(rows))
    assert s["decline_count"] is None


def test_ocf_cover_fail_excluded():
    m = _m(ocf_cover_div_3y=False)
    assert not _value_gate_pass(m, dict(VG))


def test_ocf_cover_na_passes():
    # 数据缺失标 ocf_cover_basis=na → 放行不误杀
    m = _m(ocf_cover_div_3y=None, ocf_cover_basis="na")
    assert _value_gate_pass(m, dict(VG))


def test_ocf_cover_bank_exempt():
    # 银保经营现金流结构性失真 → 口径不适用豁免（与覆盖约束同口径）
    m = _m(ocf_cover_div_3y=False, ocf_cover_basis="na_bank_insurance",
           is_bank=True)
    assert _value_gate_pass(m, dict(VG))


def _div_total_df():
    # 3 个财年每股股利0.5元 × 总股本100股 = 每年分红总额50元
    rows = [{"报告期": f"{fy}-12-31", "每股股利": 0.5, "总股本": 100,
             "进度": "实施分配"} for fy in (2023, 2024, 2025)]
    return pd.DataFrame(rows)


def _cash_df(ocf_by_year):
    rows = [{"REPORT_DATE": f"{y}-12-31 00:00:00", "NETCASH_OPERATE": v}
            for y, v in ocf_by_year.items()]
    return pd.DataFrame(rows)


def test_ocf_div_cover_3y_covered():
    r = cleaner.ocf_div_cover_3y(
        _cash_df({2023: 60.0, 2024: 80.0, 2025: 70.0}), _div_total_df(), years=3)
    assert r["div_med"] == 50.0
    assert r["ocf_med"] == 70.0
    assert r["ocf_med"] >= r["div_med"]


def test_ocf_div_cover_3y_not_covered():
    r = cleaner.ocf_div_cover_3y(
        _cash_df({2023: 10.0, 2024: 30.0, 2025: 20.0}), _div_total_df(), years=3)
    assert r["ocf_med"] < r["div_med"]


def test_ocf_div_cover_3y_insufficient_years():
    # OCF 只有2个年报 → None（缺失≠0，上层标 na 放行）
    r = cleaner.ocf_div_cover_3y(
        _cash_df({2024: 60.0, 2025: 70.0}), _div_total_df(), years=3)
    assert r["ocf_med"] is None


def test_ocf_div_cover_3y_excludes_unimplemented():
    # 预案记录不计入分红总额（只统计已实施）
    rows = [{"报告期": f"{fy}-12-31", "每股股利": 0.5, "总股本": 100,
             "进度": "实施分配"} for fy in (2023, 2024, 2025)]
    rows.append({"报告期": "2026-06-30", "每股股利": 9.9, "总股本": 100,
                 "进度": "预案"})
    r = cleaner.ocf_div_cover_3y(None, pd.DataFrame(rows), years=3)
    assert r["div_med"] == 50.0


def test_ocf_div_cover_3y_real_cache_changhong_huayi():
    # 真实缓存：长虹华意(000404) OCF 与分红总额均可算且 OCF 覆盖分红
    fin_p = ROOT / "backend" / "cache" / "cashflow" / "000404.json"
    div_p = ROOT / "backend" / "cache" / "dividend" / "000404.json"
    if not (fin_p.exists() and div_p.exists()):
        return
    cash = _load_rows(fin_p)
    div = _load_rows(div_p)
    r = cleaner.ocf_div_cover_3y(cash, div, years=3)
    assert r["ocf_med"] is not None and r["div_med"] is not None


# ---- 任务3：净利成长营收一致性 ----

import app.scoring as scoring  # noqa: E402

PARAMS = {"stale_rule_mode": "replace", "deduct_cap": 20,
          "growth_consistency": {"enabled": True, "penalty_factor": 0.5},
          "coverage_stability": {"points": 6},
          "bonus": [{"key": "np_yoy", "label": "盈利成长", "field": "np_yoy",
                     "type": "tiers", "direction": "higher",
                     "tiers": [[30, 10], [10, 8], [0, 5]]},
                    {"key": "dividend_yield", "label": "股息",
                     "field": "dividend_yield", "type": "tiers",
                     "direction": "higher", "tiers": [[4.0, 6]]}],
          "deductions": [], "vetoes": {}}


def test_growth_consistency_halves_score():
    # 净利CAGR>0 且 营收CAGR<0 → 盈利成长得分减半并标 revenue_declining
    m = _m(np_growth_cagr=5.0, revenue_cagr_3y=-2.0, np_yoy=5.0)
    out = scoring.total_score(m, PARAMS)
    assert out["detail"]["盈利成长"] == 2.5
    assert m.growth_quality_flag == "revenue_declining"


def test_growth_consistency_ok_unchanged():
    m = _m(np_growth_cagr=5.0, revenue_cagr_3y=2.0, np_yoy=5.0)
    out = scoring.total_score(m, PARAMS)
    assert out["detail"]["盈利成长"] == 5
    assert m.growth_quality_flag is None


def test_growth_consistency_revenue_missing_unchanged():
    # 营收CAGR缺失 → 不校验、不减半
    m = _m(np_growth_cagr=5.0, revenue_cagr_3y=None, np_yoy=5.0)
    out = scoring.total_score(m, PARAMS)
    assert out["detail"]["盈利成长"] == 5
    assert m.growth_quality_flag is None


def test_growth_consistency_np_negative_unchanged():
    # 净利CAGR≤0 → 不触发（盈利下降已由盈降扣分管）
    m = _m(np_growth_cagr=-1.0, revenue_cagr_3y=-2.0, np_yoy=-1.0)
    out = scoring.total_score(m, PARAMS)
    assert m.growth_quality_flag is None


def test_growth_consistency_disabled():
    p2 = dict(PARAMS)
    p2["growth_consistency"] = {"enabled": False, "penalty_factor": 0.5}
    m = _m(np_growth_cagr=5.0, revenue_cagr_3y=-2.0, np_yoy=5.0)
    out = scoring.total_score(m, p2)
    assert out["detail"]["盈利成长"] == 5
    assert m.growth_quality_flag is None
