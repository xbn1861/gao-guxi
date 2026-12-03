# -*- coding: utf-8 -*-
"""阶段4 na 显式标记回归测试：银保豁免不适用≠0分、豁免清单同步。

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


def test_bank_exempt_from_coverage_stability():
    # 银保豁免覆盖稳定性（豁免清单同步）：即使覆盖达标也不计分
    m = _m(industry="银行", is_bank=True)
    assert coverage_stability_bonus(m, PARAMS) == 0


def test_non_bank_coverage_stability_scored():
    # 非银覆盖达标 → 正常计分（不多豁免）
    assert coverage_stability_bonus(_m(), PARAMS) == 6


def test_bank_total_has_no_coverage_stability():
    # 银保总分中不含覆盖稳定性项（豁免后口径一致，靠分组排名对齐）
    m = _m(industry="银行", is_bank=True, cont_div_years=12,
           sustainable_yield=5.0, yield_basis="median_3y")
    out = total_score(m, PARAMS)
    assert "分红覆盖稳定性" not in out["detail"]


def test_na_basis_field_exists():
    # na 机制：Metrics 行级 basis 字段可承载 na_bank_insurance
    m = _m(industry="银行", is_bank=True, np_ocf_basis="na_bank_insurance",
           fcf_cover_basis="na_bank_insurance", coverage_basis="na_bank_insurance")
    assert m.np_ocf_basis == "na_bank_insurance"
    assert m.fcf_cover_basis == "na_bank_insurance"
    assert m.coverage_basis == "na_bank_insurance"
