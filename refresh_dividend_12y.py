# -*- coding: utf-8 -*-
"""分红缓存回填 12 年窗口：baostock dividend 全量重取并覆写 dividend 缓存。

背景：预筛优化需要「连续分红≥N年」，旧分红缓存只回溯 6 年。
baostock 走自建服务器无反爬限流，全量重取安全。
用法：python refresh_dividend_12y.py <分片号> <总分片数>
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

from app import baostock_source, cache, validator

CACHE_DIR = cache.CACHE_DIR / "dividend"
# 12 年窗口：最早财年 ≤ 2016 即视为已回填（当前 2026-12，FY0=2025）
MIN_FY = 2016


def main() -> None:
    chunk, nchunks = int(sys.argv[1]), int(sys.argv[2])
    symbols = sorted(p.stem for p in CACHE_DIR.glob("*.json"))
    symbols = [s for i, s in enumerate(symbols) if i % nchunks == chunk]
    print(f"分红缓存回填 12 年：分片 {chunk+1}/{nchunks}，共 {len(symbols)} 只", flush=True)
    ok, skip = 0, 0
    for i, sym in enumerate(symbols, 1):
        try:
            fp = CACHE_DIR / f"{sym}.json"
            if fp.exists():
                raw = json.loads(fp.read_text(encoding="utf-8"))
                years = [int(str(r.get("报告期", r.get("除权除息日", "")))[:4])
                         for r in raw.get("rows", []) if r.get("报告期") or r.get("除权除息日")]
                if years and min(years) <= MIN_FY:
                    skip += 1
                    continue
            df = baostock_source.dividend(sym)
            if df is None or df.empty:
                continue
            okk, _ = validator.validate_df("dividend", df)
            if not okk:
                continue
            cache._write(fp, df)
            ok += 1
        except Exception as e:
            print(f"[失败] {sym}: {str(e)[:80]}", flush=True)
        if i % 50 == 0 or i == len(symbols):
            print(f"[{i}/{len(symbols)}] 已回填 {ok} 跳过 {skip}", flush=True)
    print(f"完成：回填 {ok}，跳过 {skip}", flush=True)


if __name__ == "__main__":
    main()
