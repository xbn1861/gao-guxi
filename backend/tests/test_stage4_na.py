# -*- coding: utf-8 -*-
"""阶段4 na 显式标记回归测试：银保不适用≠0分、豁免口径。

阶段4收尾裁决：覆盖稳定性对银保**同口径计分**（能算出的项不豁免）；
净现比/FCF 豁免保留（字段确实算不出时 na 标记）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import load_params  # noqa: E402
from app.scoring import Metrics, coverage_stability_bonus, total_score  # noqa: E402

PARAMS = load_params(refresh=True)


def _m(**kw):
    base = dict(symbol="000000", name="测试", industry="", close=10.0,
                coverage_ocf=1.2, coverage_fcf=0.8)
    base.update(kw)
    return Metrics(**base)


def test_bank_coverage_stability_scored():
    # 银保覆盖达标 → 与全行业同口径正常得6分（能算出的项不豁免）
    m = _m(industry="银行", is_bank=True)
    assert coverage_stability_bonus(m, PARAMS) == 6


def test_bank_coverage_stability_zero_when_below():
    # 银保覆盖不达标 → 0分，与非银同口径
    m = _m(industry="银行", is_bank=True, coverage_ocf=0.5, coverage_fcf=0.4)
    assert coverage_stability_bonus(m, PARAMS) == 0


def test_non_bank_coverage_stability_scored():
    # 非银覆盖达标 → 正常计分（行为不变）
    assert coverage_stability_bonus(_m(), PARAMS) == 6


def test_bank_total_has_coverage_stability():
    # 银保总分中含覆盖稳定性项（同口径计分）
    m = _m(industry="银行", is_bank=True, cont_div_years=12,
           sustainable_yield=5.0, yield_basis="median_3y")
    out = total_score(m, PARAMS)
    assert out["detail"]["分红覆盖稳定性"] == 6


def test_na_basis_field_exists():
    # na 机制：净现比/FCF 确实算不出时行级 basis = na_bank_insurance
    m = _m(industry="银行", is_bank=True, np_ocf_basis="na_bank_insurance",
           fcf_cover_basis="na_bank_insurance")
    assert m.np_ocf_basis == "na_bank_insurance"
    assert m.fcf_cover_basis == "na_bank_insurance"
