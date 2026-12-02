# -*- coding: utf-8 -*-
"""带日期的本地缓存层：慢变数据按 TTL 缓存，避免每天全量重拉。

- 缓存文件：backend/cache/<kind>/<symbol>.json，内容 {"date": "YYYY-MM-DD", "rows": [...]}。
- TTL 内直接用缓存；过期/缺失才真正拉取；拉取成功才写缓存（失败不缓存，下次重试）。
- TTL 口径：自然日差。ttl=0 表示仅当日有效（日K类，收盘价每天变），
  ttl=5 表示 5 天内有效（财务/分红类，季度级慢变数据）。
- GitHub Actions 运行器无状态：缓存目录随仓库提交持久化（workflow 提交步骤带上 cache/），
  每天只增量补写过期的股票，其余走本地缓存——速度和限流压力都大幅下降。
"""
import json
import logging
from datetime import date
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

log = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"   # backend/cache/


def get_df(kind: str, symbol: str, fetch_fn: Callable,
           ttl_days: int) -> Optional[pd.DataFrame]:
    """带 TTL 的 DataFrame 缓存。

    命中：返回缓存 DataFrame（JSON 往返，字符串/数值类型）；
    未命中：调用 fetch_fn()（无参，由调用方用 lambda 绑定 symbol），
    成功且非空才写缓存；fetch_fn 的异常原样抛出，由调用方决定降级。
    """
    path = CACHE_DIR / kind / f"{symbol}.json"
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            age = (date.today() - date.fromisoformat(raw["date"])).days
            if age <= ttl_days and raw.get("rows"):
                return pd.DataFrame.from_records(raw["rows"])
        except Exception:
            pass  # 坏缓存视为未命中
    df = fetch_fn()
    if df is None or df.empty:
        return df
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # to_json 处理 numpy 类型与 NaN→null，round-trip 后 cleaner 层按列名容错读取
        rows = json.loads(df.to_json(orient="records", force_ascii=False))
        path.write_text(json.dumps({"date": date.today().isoformat(), "rows": rows},
                                   ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log.warning("缓存写入失败[%s/%s]: %s", kind, symbol, e)
    return df
