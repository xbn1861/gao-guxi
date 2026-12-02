# -*- coding: utf-8 -*-
"""负缓存（miss 记忆）测试：全源失败/校验失败后，TTL 内跳过拉取，过期后重试。"""
import json
from datetime import date, timedelta

import pytest

from app import cache


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    d = tmp_path / "cache"
    monkeypatch.setattr(cache, "CACHE_DIR", d)
    return d


def _write_miss(kind, symbol, days_ago=0):
    p = cache.CACHE_DIR / kind / f"{symbol}.miss.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({
        "date": (date.today() - timedelta(days=days_ago)).isoformat(),
        "reason": "test"}), encoding="utf-8")


def test_miss_written_on_empty_fetch(cache_dir):
    """全源返回空 → 写负缓存标记。"""
    calls = []

    def fetch():
        calls.append(1)
        return None

    out = cache.get_df("dividend", "600000", fetch, ttl_days=5)
    assert out is None
    assert len(calls) == 1
    assert (cache.CACHE_DIR / "dividend" / "600000.miss.json").exists()


def test_miss_skips_fetch_within_ttl(cache_dir):
    """TTL 内负缓存命中 → 不调用 fetch_fn。"""

    def fetch():
        raise AssertionError("负缓存命中后不应再拉取")

    _write_miss("financial", "603049")
    out = cache.get_df("financial", "603049", fetch, ttl_days=5)
    assert out is None


def test_miss_expired_retries_fetch(cache_dir):
    """负缓存过期（>5 天）→ 重新拉取。"""
    _write_miss("financial", "603049", days_ago=6)
    calls = []

    def fetch():
        calls.append(1)
        return None

    cache.get_df("financial", "603049", fetch, ttl_days=5)
    assert len(calls) == 1


def test_miss_skips_fetch_but_uses_fallback(cache_dir):
    """负缓存命中且有过期有效缓存 → 回退旧缓存，不拉取。"""
    import pandas as pd
    path = cache.CACHE_DIR / "dividend" / "600000.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "date": (date.today() - timedelta(days=9)).isoformat(),
        "rows": [{"报告期": "2025-12-31", "每股股利(税前)": "0.5"}]},
        ensure_ascii=False), encoding="utf-8")
    _write_miss("dividend", "600000")

    def fetch():
        raise AssertionError("负缓存命中后不应再拉取")

    out = cache.get_df("dividend", "600000", fetch, ttl_days=5)
    assert isinstance(out, pd.DataFrame)
    assert not out.empty


def test_fresh_cache_beats_miss(cache_dir):
    """正缓存新鲜（TTL 内）→ 直接用缓存，负缓存不干扰。"""
    _write_miss("dividend", "600000")
    path = cache.CACHE_DIR / "dividend" / "600000.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "date": date.today().isoformat(),
        "rows": [{"报告期": "2025-12-31", "每股股利(税前)": "0.5"}]},
        ensure_ascii=False), encoding="utf-8")

    def fetch():
        raise AssertionError("新鲜缓存命中后不应再拉取")

    out = cache.get_df("dividend", "600000", fetch, ttl_days=5)
    assert out is not None and len(out) == 1


def test_miss_file_not_confused_with_cache(cache_dir):
    """data_date 不应把 .miss.json 当缓存文件读。"""
    _write_miss("financial", "600000")
    assert cache.data_date(["financial"], "600000") is None
