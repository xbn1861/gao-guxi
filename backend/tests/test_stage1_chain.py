# -*- coding: utf-8 -*-
"""阶段1数据链路修复回归测试：毫秒时间戳财年、ISO日期写入、股息率词表、源预清洗。

案例来源：2026-12-03 阶段1实施——分红缓存报告期被 to_json 写成毫秒时间戳
（978220800000 → _fy_of 取前4位成 9782 年，连续分红年数全废）；
「现金分红-股息率」列 % 字符串漏词表被校验拒收（002091/600036 全 miss）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import cache, cleaner  # noqa: E402
from app.sanitize import sanitize_df  # noqa: E402


def test_fy_of_millisecond_timestamp():
    # 毫秒时间戳（旧缓存 to_json 残留）必须解析为正确年份，不能取前4位成 9782
    assert cleaner._fy_of(978220800000) == 2000          # 2000-12-31 UTC
    assert cleaner._fy_of("978220800000") == 2000
    assert cleaner._fy_of(1735603200000) == 2024
    # 正常日期串口径不变
    assert cleaner._fy_of("2024-12-31") == 2024
    assert cleaner._fy_of("20240630") == 2024


def test_fy_of_millisecond_propagates_to_cont_years():
    # 报告期为毫秒时间戳的分红表 → 连续分红年数必须可算（曾全废为 1/0）
    rows = [
        {"report": 1703980800000, "per_share": 0.2},   # 2023
        {"report": 1735603200000, "per_share": 0.2},   # 2024
        {"report": 1767139200000, "per_share": 0.2},   # 2025
    ]
    df = pd.DataFrame(rows).rename(columns={"report": "报告期", "per_share": "每股股利"})
    m = cleaner.dividend_metrics(df, 10.0, pd.Timestamp("2026-12-03"))
    assert m["cont_years"] == 3
    assert m["fy0"] == 2025


def test_cache_write_keeps_iso_dates(tmp_path, monkeypatch):
    # 缓存写入必须保持日期列为 ISO 字符串，不得写成毫秒时间戳
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    df = pd.DataFrame({"报告期": pd.to_datetime(["2024-06-30", "2025-06-30"]),
                       "每股股利": [0.2, 0.2]})
    cache._write(tmp_path / "dividend" / "000000.json", df)
    raw = json.loads((tmp_path / "dividend" / "000000.json").read_text())
    assert raw["rows"][0]["报告期"].startswith("2024-06-30")


def test_sanitize_dividend_yield_hint():
    # 「现金分红-股息率」列的 % 字符串必须剥（词表漏「股息率」曾致整源被拒收）
    df = pd.DataFrame({"现金分红-股息率": ["5.2%", "4.1%"]})
    out, stats = sanitize_df(df)
    assert out["现金分红-股息率"].tolist() == [5.2, 4.1]
    assert stats["现金分红-股息率"] == 2
