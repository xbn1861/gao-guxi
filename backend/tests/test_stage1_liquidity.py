# -*- coding: utf-8 -*-
"""阶段1流动性过滤回归测试：成交额下限（缺失不误杀）+ 停牌剔除。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import load_params  # noqa: E402
from app.snapshot import first_stage_candidates  # noqa: E402


def _spot(rows):
    return pd.DataFrame(rows)


def test_amount_min_filters_low_liquidity():
    # 成交额 300万 < 500万 → 出局；600万 → 保留
    spot = _spot([
        {"symbol": "600001", "name": "低流动", "close": 10.0, "pb": 0.8, "pe": 10,
         "turnover": 0.5, "industry": "电力", "amount": 3000000.0},
        {"symbol": "600002", "name": "正常流动", "close": 10.0, "pb": 0.8, "pe": 10,
         "turnover": 0.5, "industry": "电力", "amount": 6000000.0},
    ])
    out = first_stage_candidates(spot, load_params(refresh=True))
    assert out["symbol"].tolist() == ["600002"]


def test_amount_missing_not_killed():
    # 成交额缺失 → 不误杀（缺失≠出局）
    spot = _spot([
        {"symbol": "600003", "name": "缺成交额", "close": 10.0, "pb": 0.8, "pe": 10,
         "turnover": 0.5, "industry": "电力", "amount": None},
    ])
    out = first_stage_candidates(spot, load_params(refresh=True))
    assert len(out) == 1


def test_suspended_excluded():
    # 停牌（最新价缺失）→ 剔除
    spot = _spot([
        {"symbol": "600004", "name": "停牌股", "close": None, "pb": 0.8, "pe": 10,
         "turnover": 0.0, "industry": "电力", "amount": 6000000.0},
        {"symbol": "600005", "name": "正常股", "close": 10.0, "pb": 0.8, "pe": 10,
         "turnover": 0.5, "industry": "电力", "amount": 6000000.0},
    ])
    out = first_stage_candidates(spot, load_params(refresh=True))
    assert out["symbol"].tolist() == ["600005"]


def test_no_amount_column_skips_filter():
    # 快照源无成交额列（如腾讯）→ 过滤自然跳过
    spot = _spot([
        {"symbol": "600006", "name": "无列", "close": 10.0, "pb": 0.8, "pe": 10,
         "turnover": 0.5, "industry": "电力"},
    ])
    out = first_stage_candidates(spot, load_params(refresh=True))
    assert len(out) == 1
