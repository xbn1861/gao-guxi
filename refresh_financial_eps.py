# -*- coding: utf-8 -*-
"""财务缓存一次性回填 EPS：baostock financial 全量重取并覆写 financial 缓存。

背景：baostock_source.financial 新增「每股收益」（epsTTM）列后，
存量财务缓存仍是旧四列；分红率兜底口径 DPS/EPS 需要该列。
baostock 走自建服务器无反爬限流，全量重取安全。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

from app import baostock_source, cache, validator

CACHE_DIR = cache.CACHE_DIR / "financial"


def main() -> None:
    chunk, nchunks = int(sys.argv[1]), int(sys.argv[2])
    symbols = sorted(p.stem for p in CACHE_DIR.glob("*.json"))
    symbols = [s for i, s in enumerate(symbols) if i % nchunks == chunk]
    print(f"财务缓存回填 EPS：分片 {chunk+1}/{nchunks}，共 {len(symbols)} 只", flush=True)
    ok = 0
    for i, sym in enumerate(symbols, 1):
        try:
            # 已有每股收益列的跳过（重复运行不重做）
            fp = CACHE_DIR / f"{sym}.json"
            if fp.exists():
                raw = json.loads(fp.read_text(encoding="utf-8"))
                if raw.get("rows") and "每股收益" in raw["rows"][0]:
                    continue
            df = baostock_source.financial(sym)
            if df is None or df.empty or "每股收益" not in df.columns:
                continue
            okk, _ = validator.validate_df("financial", df)
            if not okk:
                continue
            cache._write(CACHE_DIR / f"{sym}.json", df)
            ok += 1
        except Exception as e:
            print(f"[失败] {sym}: {str(e)[:80]}", flush=True)
        if i % 50 == 0 or i == len(symbols):
            print(f"[{i}/{len(symbols)}] 已回填 {ok}", flush=True)
    print(f"完成：回填 {ok}/{len(symbols)}", flush=True)


if __name__ == "__main__":
    main()
