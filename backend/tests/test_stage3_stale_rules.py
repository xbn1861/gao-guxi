# -*- coding: utf-8 -*-
"""阶段3失效项清理回归测试：替换逻辑/死档清理/死参无残留。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import load_params  # noqa: E402
from app.scoring import Metrics, total_score  # noqa: E402

PARAMS = load_params(refresh=True)


def _m(**kw):
    base = dict(symbol="000000", name="测试", industry="", close=10.0,
                dividend_yield=4.5, coverage_ocf=1.2, coverage_fcf=0.8)
    base.update(kw)
    return Metrics(**base)


def test_replace_mode_uses_coverage_stability():
    # replace 模式：分红率单年评分被替换为分红覆盖稳定性
    out = total_score(_m(payout_ratio=50), PARAMS)
    assert "分红覆盖稳定性" in out["detail"]
    # 原 payout_ratio tiers 不再计分（50 落在 [30,70)→6 已被替换）
    assert out["detail"].get("分红率") is None


def test_replace_mode_no_free_points():
    # 覆盖不达标/缺失 → 覆盖稳定性不加分（不得白送分）
    out = total_score(_m(coverage_ocf=0.5, coverage_fcf=0.3, payout_ratio=50), PARAMS)
    assert "分红覆盖稳定性" not in out["detail"]
    out2 = total_score(_m(coverage_ocf=None, coverage_fcf=None, payout_ratio=50), PARAMS)
    assert "分红覆盖稳定性" not in out2["detail"]


def test_keep_mode_old_behavior():
    # keep 模式：保留原单年分红率评分（二选一参数化）
    p = copy.deepcopy(PARAMS)
    p["stale_rule_mode"] = "keep"
    out = total_score(_m(payout_ratio=50, coverage_ocf=None, coverage_fcf=None), p)
    assert "分红覆盖稳定性" not in out["detail"]
    assert out["detail"].get("分红率") == 6


def test_payout_90_tier_zero():
    # [90,2] 死档已清理：payout ≥90 → 0 分（不得白送分）
    p = copy.deepcopy(PARAMS)
    p["stale_rule_mode"] = "keep"
    out = total_score(_m(payout_ratio=95, coverage_ocf=None, coverage_fcf=None), p)
    assert out["detail"].get("分红率", 0) == 0


def test_pe_max_999_no_residual():
    # pe_max=999 死参无残留（阶段1已激活为 20/30）
    assert PARAMS.get("prefilter", {}).get("pe_max") == 20.0
    assert PARAMS.get("prefilter", {}).get("pe_max_fi") == 30.0
    root = Path(__file__).resolve().parent.parent.parent
    for f in ("backend/app/strategy_params.json", "backend/app/snapshot.py"):
        assert "999" not in (root / f).read_text(encoding="utf-8")


def test_div_gap_label_historical():
    # 分红断档扣分口径明确为历史断档
    labels = [r.get("label") for r in PARAMS.get("deductions", [])]
    assert "历史分红断档" in labels
