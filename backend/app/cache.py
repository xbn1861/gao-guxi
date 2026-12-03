# -*- coding: utf-8 -*-
"""带日期的本地缓存层：慢变数据按 TTL 缓存，避免每天全量重拉。

- 缓存文件：backend/cache/<kind>/<symbol>.json，内容 {"date": "YYYY-MM-DD", "rows": [...]}。
- TTL 内直接用缓存；过期/缺失才真正拉取；拉取成功才写缓存（失败不缓存，下次重试）。
- TTL 口径：自然日差。ttl=0 表示仅当日有效（日K类，收盘价每天变），
  ttl=5 表示 5 天内有效（财务/分红类，季度级慢变数据）。
- GitHub Actions 运行器无状态：缓存目录随仓库提交持久化（workflow 提交步骤带上 cache/），
  每天只增量补写过期的股票，其余走本地缓存——速度和限流压力都大幅下降。
- 负缓存：某只股票全源失败/校验失败时写入 <symbol>.miss.json 记忆（默认 5 天），
  期间跳过整条源链不再白拉（每次重试 4-5 源 × 3 次重试 × 等待，单股可达分钟级）。
"""
import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from . import validator
from .sanitize import sanitize_df

log = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"   # backend/cache/

MISS_TTL_DAYS = 5   # 负缓存：全源失败/校验失败的记忆天数（过期后重新尝试拉取）


def _write(path: Path, df: pd.DataFrame) -> None:
    """写入缓存文件（today 日期戳 + rows）。写入前强制过清洗门禁（兜底，正常已在 get_df 清洗）。"""
    df, stats = sanitize_df(df)
    if stats:
        log.info("写入门禁清洗[%s]: %s", path.stem, stats)
    path.parent.mkdir(parents=True, exist_ok=True)
    # to_json 处理 numpy 类型与 NaN→null，round-trip 后 cleaner 层按列名容错读取；
    # date_format="iso"：日期列保持 ISO 字符串，否则 datetime 被写成毫秒时间戳
    #（2026-12-03 实测：分红报告期变 978220800000，_fy_of 取前4位成 9782 年，cont 全废）
    rows = json.loads(df.to_json(orient="records", force_ascii=False, date_format="iso"))
    path.write_text(json.dumps({"date": date.today().isoformat(), "rows": rows},
                               ensure_ascii=False), encoding="utf-8")


def _miss_path(kind: str, symbol: str) -> Path:
    return CACHE_DIR / kind / f"{symbol}.miss.json"


def _write_miss(kind: str, symbol: str, reason: str) -> None:
    """写入负缓存标记：该股本次全源未取到可用数据，miss_ttl_days 内跳过重拉。"""
    p = _miss_path(kind, symbol)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"date": date.today().isoformat(), "reason": reason},
                            ensure_ascii=False), encoding="utf-8")


def miss_cached(kind: str, symbol: str, ttl_days: int) -> bool:
    """负缓存命中：近期已知取不到数据的股票，跳过整条源链。"""
    p = _miss_path(kind, symbol)
    if not p.exists():
        return False
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        age = (date.today() - date.fromisoformat(str(raw.get("date"))[:10])).days
        return age <= ttl_days
    except Exception:
        return False


def get_df(kind: str, symbol: str, fetch_fn: Callable,
           ttl_days: int) -> Optional[pd.DataFrame]:
    """带 TTL 的 DataFrame 缓存。

    命中：返回缓存 DataFrame（JSON 往返，字符串/数值类型）；
    未命中：调用 fetch_fn()（无参，由调用方用 lambda 绑定 symbol），
    成功且非空才写缓存；fetch_fn 失败/返回空时回退过期缓存兜底
    （与 get_df_incremental 口径对齐：旧数据继续展示，好过丢失）。
    """
    path = CACHE_DIR / kind / f"{symbol}.json"
    fallback = None    # 过期但校验通过的缓存：拉取失败时的兜底
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if raw.get("rows"):
                cached = pd.DataFrame.from_records(raw["rows"])
                age = (date.today() - date.fromisoformat(raw["date"])).days
                if age <= ttl_days:
                    ok, issues = validator.validate_df(kind, cached)
                    if not ok:
                        # 复核失败：缓存数据不完整/不准确 → 视为未命中重新拉取
                        log.warning("缓存复核失败[%s/%s]: %s → 重新拉取",
                                    kind, symbol, "; ".join(issues))
                    else:
                        return cached
                elif not cached.empty:
                    # 过期缓存先留作兜底（校验通过的才可兜底）
                    ok, _ = validator.validate_df(kind, cached)
                    if ok:
                        fallback = cached
        except Exception:
            pass  # 坏缓存视为未命中
    # 负缓存命中：近期已知取不到，跳过整条源链（宁可回落旧数据/空，不白烧限流额度）
    if miss_cached(kind, symbol, MISS_TTL_DAYS):
        if fallback is not None:
            log.info("负缓存命中[%s/%s]，跳过拉取回退旧缓存", kind, symbol)
            return fallback
        return None
    try:
        df = fetch_fn()
    except Exception as e:
        if fallback is not None:
            log.warning("拉取失败[%s/%s]，回退过期缓存: %s", kind, symbol, e)
            return fallback
        raise
    if df is None or df.empty:
        if fallback is not None:
            log.warning("拉取为空[%s/%s]，回退过期缓存", kind, symbol)
            return fallback
        _write_miss(kind, symbol, "全源返回空")
        return df
    # 写入门禁：源数据先清洗（布尔/百分号/中文单位/空占位）再校验
    df, stats = sanitize_df(df)
    if stats:
        log.info("源数据清洗[%s/%s]: %s", kind, symbol, stats)
    ok, issues = validator.validate_df(kind, df)
    if not ok:
        # 校验失败：数据不写缓存（避免脏数据长期污染），本次照常返回由上层降级；
        # 同时记负缓存——该源链短期内拉不到合格数据，别下次再整条重试
        log.warning("拉取数据校验失败[%s/%s]: %s → 不写入缓存",
                    kind, symbol, "; ".join(issues))
        _write_miss(kind, symbol, "校验失败: " + "; ".join(issues))
        return df
    try:
        _write(path, df)
    except Exception as e:
        log.warning("缓存写入失败[%s/%s]: %s", kind, symbol, e)
    return df


def data_date(kinds: list, symbol: str) -> Optional[str]:
    """五类缓存文件中最旧的刷新日期（'YYYY-MM-DD'），全缺返回 None。

    用于 data.json 每行的「数据截至」：最旧一类缓存的新鲜度即该行整体新鲜度
    （各缓存文件的 date 字段 = 最近一次成功刷新日）。
    """
    dates = []
    for kind in kinds:
        path = CACHE_DIR / kind / f"{symbol}.json"
        if not path.exists():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if raw.get("date") and raw.get("rows"):
                dates.append(str(raw["date"])[:10])
        except Exception:
            continue
    return min(dates) if dates else None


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
                # 写入门禁：新拉数据先清洗再合并校验
                new, stats = sanitize_df(new)
                if stats:
                    log.info("源数据清洗[%s/%s]: %s", kind, symbol, stats)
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
