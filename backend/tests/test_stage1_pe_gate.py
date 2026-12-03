# -*- coding: utf-8 -*-
"""阶段1 PE_TTM 上限回归测试：非银 PE≤20、银行/保险分组阈值、亏损排除保留。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import load_params  # noqa: E402
from app.snapshot import first_stage_candidates  # noqa: E402


def _spot(pe, industry, symbol="600000", name="测试股"):
    return pd.DataFrame([{
        "symbol": symbol, "name": name, "close": 10.0,
        "pb": 0.8, "pe": pe, "turnover": 0.5, "industry": industry,
    }])


def _params():
    return load_params(refresh=True)


def test_pe_cap_excludes_high_pe_non_bank():
    # 非银 PE=25 > 20 → 预筛出局（低PB高PE价值陷阱）
    out = first_stage_candidates(_spot(25.0, "医药制造"), _params())
    assert out.empty


def test_pe_cap_bank_grouped_threshold():
    # 银行 PE=25 > 20 但 ≤ 分组阈值 30 → 保留
    out = first_stage_candidates(_spot(25.0, "银行"), _params())
    assert len(out) == 1
    # 银行 PE=35 > 30 → 出局
    out2 = first_stage_candidates(_spot(35.0, "银行"), _params())
    assert out2.empty


def test_pe_zero_still_excluded():
    # PE 缺失/为 0（亏损口径）→ 仍排除
    assert first_stage_candidates(_spot(0.0, "电力"), _params()).empty


def test_pe_cap_live_values():
    # 正常股 PE=10 → 保留
    out = first_stage_candidates(_spot(10.0, "电力"), _params())
    assert len(out) == 1
