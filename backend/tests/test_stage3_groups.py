# -*- coding: utf-8 -*-
"""阶段3分组排名框架回归测试：有行业分组/unknown回退/缺失不报错。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.classifier import group_of, rank_groups  # noqa: E402
from app.params import load_params  # noqa: E402

PARAMS = load_params(refresh=True)
GM = PARAMS.get("rank_group_map", {})


def test_group_of():
    # 分组映射：关键词命中 → 银行/保险；未命中 → 其他；缺失 → None（回退全体）
    assert group_of("银行", GM) == "银行"
    assert group_of("保险Ⅱ", GM) == "保险"
    assert group_of("多元化金融服务", GM) == "保险"
    assert group_of("电力", GM) == "其他"
    assert group_of("", GM) is None
    assert group_of("unknown", GM) is None
    assert group_of(None, GM) is None


def test_rank_groups_with_industry():
    # 行业可得：按分组归一化排名（组内 1..n），rank_basis=分组名
    rows = [
        {"symbol": "600000", "industry": "银行", "score_total": 100},
        {"symbol": "600001", "industry": "电力", "score_total": 95},
        {"symbol": "600002", "industry": "银行", "score_total": 90},
        {"symbol": "600003", "industry": "保险", "score_total": 85},
    ]
    out = rank_groups(rows, PARAMS)
    assert out[0]["rank_in_group"] == 1 and out[0]["rank_basis"] == "银行"
    assert out[2]["rank_in_group"] == 2 and out[2]["rank_basis"] == "银行"
    assert out[3]["rank_in_group"] == 1 and out[3]["rank_basis"] == "保险"
    assert out[1]["rank_in_group"] == 1 and out[1]["rank_basis"] == "其他"


def test_rank_groups_unknown_fallback():
    # 行业 unknown/缺失 → 回退全体排名，rank_basis=overall_fallback
    rows = [
        {"symbol": "600000", "industry": "unknown", "score_total": 100},
        {"symbol": "600001", "industry": "", "score_total": 90},
    ]
    out = rank_groups(rows, PARAMS)
    assert out[0]["rank_basis"] == "overall_fallback" and out[0]["rank_in_group"] == 1
    assert out[1]["rank_basis"] == "overall_fallback" and out[1]["rank_in_group"] == 2


def test_rank_groups_missing_industry_no_error():
    # 行业键缺失（None）→ 不报错，回退全体
    rows = [{"symbol": "600000", "score_total": 100}]
    out = rank_groups(rows, PARAMS)
    assert out[0]["rank_basis"] == "overall_fallback"
