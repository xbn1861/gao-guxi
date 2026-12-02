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
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from . import validator

log = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"   # backend/cache/


def _write(path: Path, df: pd.DataFrame) -> None:
    """写入缓存文件（today 日期戳 + rows）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    # to_json 处理 numpy 类型与 NaN→null，round-trip 后 cleaner 层按列名容错读取
    rows = json.loads(df.to_json(orient="records", force_ascii=False))
    path.write_text(json.dumps({"date": date.today().isoformat(), "rows": rows},
                               ensure_ascii=False), encoding="utf-8")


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
                df = pd.DataFrame.from_records(raw["rows"])
                ok, issues = validator.validate_df(kind, df)
                if not ok:
                    # 复核失败：缓存数据不完整/不准确 → 视为未命中重新拉取
                    log.warning("缓存复核失败[%s/%s]: %s → 重新拉取",
                                kind, symbol, "; ".join(issues))
                else:
                    return df
        except Exception:
            pass  # 坏缓存视为未命中
    df = fetch_fn()
    if df is None or df.empty:
        return df
    ok, issues = validator.validate_df(kind, df)
    if not ok:
        # 校验失败：数据不写缓存（避免脏数据长期污染），本次照常返回由上层降级
        log.warning("拉取数据校验失败[%s/%s]: %s → 不写入缓存",
                    kind, symbol, "; ".join(issues))
        return df
    try:
        _write(path, df)
    except Exception as e:
        log.warning("缓存写入失败[%s/%s]: %s", kind, symbol, e)
    return df


def get_df_incremental(kind: str, symbol: str, fetch_fn: Callable,
                       date_col: str, max_stale_days: int = 30) -> Optional[pd.DataFrame]:
    """按日期增量合并的缓存（日K类：每天只补缺失日，不重拉全段历史）。

    fetch_fn(start, end) -> df：start 为 'YYYY-MM-DD' 或 None（None=全量窗口）。
    - 缓存存在且距今天数 <= max_stale_days：只拉「缓存最新日期次日 → 今天」的缺失区间，
      与缓存按 date_col 去重（保留新源）合并后写回——每次增量只拉 1~2 行；
    - 缓存缺失/过期/坏文件：fetch_fn(None, today) 全量拉取后写入。
    """
    path = CACHE_DIR / kind / f"{symbol}.json"
    today = date.today().isoformat()
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cached = pd.DataFrame.from_records(raw["rows"])
            age = (date.today() - date.fromisoformat(raw["date"])).days
            if age <= max_stale_days and not cached.empty and date_col in cached.columns:
                last = str(cached[date_col].max())[:10]
                start = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
                try:
                    new = fetch_fn(start, today)
                except Exception as e:
                    # 增量失败用旧缓存兜底，绝不回退全量重拉（全量是封禁来源）
                    log.warning("增量拉取失败[%s/%s]，用缓存兜底: %s", kind, symbol, e)
                    return cached
                if new is None or new.empty:
                    return cached
                merged = (pd.concat([cached, new], ignore_index=True)
                          .drop_duplicates(subset=[date_col], keep="last")
                          .sort_values(date_col))
                validator.check_overlap(cached, new, date_col, kind, symbol)
                ok, issues = validator.validate_df(kind, merged)
                if not ok:
                    # 合并后校验失败：不写回脏数据，用旧缓存兜底
                    log.warning("合并后校验失败[%s/%s]: %s → 用旧缓存",
                                kind, symbol, "; ".join(issues))
                    return cached
                _write(path, merged)
                return merged
        except Exception:
            pass  # 坏缓存 → 走全量
    df = fetch_fn(None, today)
    if df is None or df.empty:
        return df
    ok, issues = validator.validate_df(kind, df)
    if not ok:
        log.warning("拉取数据校验失败[%s/%s]: %s → 不写入缓存",
                    kind, symbol, "; ".join(issues))
        return df
    try:
        _write(path, df)
    except Exception as e:
        log.warning("缓存写入失败[%s/%s]: %s", kind, symbol, e)
    return df
