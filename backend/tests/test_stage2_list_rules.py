# -*- coding: utf-8 -*-
"""阶段2「80只」三口径回归测试：截断/不凑数/final_list 自然浮动。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from build_static import apply_truncate  # noqa: E402


def _rows(n):
    # 综合分降序模拟：score_total 从高到低
    return [{"symbol": f"{600000 + i}", "score_total": 100 - i} for i in range(n)]


def test_truncate_over_cap():
    # 达标 90 > cap 80 → 取前 80，超出 10 只标记 truncated
    rows = _rows(90)
    final, hard, truncated = apply_truncate(rows, 80)
    assert hard == 90 and len(final) == 80 and truncated is True
    assert all(r.get("truncated") is True for r in rows[80:])
    assert all("truncated" not in r for r in rows[:80])


def test_under_cap_no_padding():
    # 达标 37 < cap 80 → 不凑数，final_list 自然浮动
    rows = _rows(37)
    final, hard, truncated = apply_truncate(rows, 80)
    assert hard == 37 and len(final) == 37 and truncated is False
    assert all("truncated" not in r for r in final)


def test_exact_cap_no_truncate():
    # 恰好等于 cap → 不标记
    rows = _rows(80)
    final, hard, truncated = apply_truncate(rows, 80)
    assert hard == 80 and len(final) == 80 and truncated is False
