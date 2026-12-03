# -*- coding: utf-8 -*-
"""一次性存量缓存清洗：全部缓存文件走 sanitize_df 就地规范化（幂等，可重复跑）。

用途：写入门禁（app/sanitize.py）落地时，把历史存量里的脏值
（布尔占位/百分号字符串/中文单位/空占位）清一次，让存量与新写入同口径。
跑法（backend 目录）：/usr/local/bin/python3 sanitize_cache.py
"""
import json
import pathlib
import sys

import pandas as pd

from app.sanitize import sanitize_df

CACHE_DIR = pathlib.Path(__file__).resolve().parent / "cache"
KINDS = ["financial", "dividend", "cashflow", "pb_hist", "kline"]


def main() -> int:
    total_files = total_dirty = 0
    for kind in KINDS:
        for p in sorted((CACHE_DIR / kind).glob("*.json")):
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[跳过] {p.name}: 坏文件 {e}")
                continue
            rows = raw.get("rows")
            if not rows:
                continue
            df = pd.DataFrame.from_records(rows)
            df, stats = sanitize_df(df)
            new_rows = json.loads(df.to_json(orient="records", force_ascii=False))
            total_files += 1
            if new_rows != rows:
                raw["rows"] = new_rows
                p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
                n = sum(stats.values())
                total_dirty += n
                print(f"[清洗] {kind}/{p.name}: {stats}（共 {n} 条）")
    print(f"完成：扫描 {total_files} 个文件，清洗 {total_dirty} 条脏值")
    return 0


if __name__ == "__main__":
    sys.exit(main())
