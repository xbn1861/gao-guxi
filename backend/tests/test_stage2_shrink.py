# -*- coding: utf-8 -*-
"""阶段2预筛收缩监控回归测试：覆盖率统计/抽样回捞触发/限流纪律。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from app.snapshot import shrink_coverage_stats  # noqa: E402
from scrape_cont_div_web import _pick  # noqa: E402


def _cand(symbols):
    return pd.DataFrame({"symbol": symbols})


def test_coverage_stats_full():
    # 候选 10 只：6 只映射命中、2 只昨日入表补充、8 只本地兜底命中
    cand = _cand([f"{600000 + i}" for i in range(10)])
    stats = shrink_coverage_stats(
        cand,
        {f"{600000 + i}": 12 for i in range(6)},
        {"600006", "600007"},
        {f"{600000 + i}": 12 for i in range(8)},
        cont_min=10)
    assert stats["candidates"] == 10
    assert stats["mapping_hits"] == 6
    assert stats["prev_hits"] == 2
    assert stats["fallback_hits"] == 8
    assert stats["coverage"] == 0.6


def test_coverage_below_threshold():
    # 覆盖率 0.5 < 0.95 → 应触发告警（统计值即判定依据）
    stats = shrink_coverage_stats(
        _cand(["600000", "600001"]), {"600000": 12}, set(), {}, cont_min=10)
    assert stats["coverage"] < 0.95


def test_coverage_empty_candidates():
    # 空候选 → 覆盖率 0 不报错
    stats = shrink_coverage_stats(_cand([]), {"600000": 12}, set(), {})
    assert stats["candidates"] == 0 and stats["coverage"] == 0.0


def test_pick_ratio_sampling():
    # 比例 0.2 × 候选 10 → 抽 2 只
    assert _pick([f"{600000 + i}" for i in range(10)], 20, 0.2) == ["600000", "600001"]
    # 比例 1.0 × 候选 5，sample 上限 3 → 3 只（受上限）
    assert len(_pick([f"{600000 + i}" for i in range(5)], 3, 1.0)) == 3
    # 空候选 → 空
    assert _pick([], 20, 0.2) == []


def test_backfill_rate_limit_discipline():
    # 限流纪律：回捞必须逐只节流（time.sleep）+ 失败即停（break），不得重试探测
    src = (ROOT / "scrape_cont_div_web.py").read_text(encoding="utf-8")
    assert "time.sleep(1.0)" in src
    body = src[src.index("def backfill"):src.index("def main")]
    assert "break" in body          # 失败即停
    assert "retry" not in body.lower()   # 无重试探测
