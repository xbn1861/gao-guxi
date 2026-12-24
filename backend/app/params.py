# -*- coding: utf-8 -*-
"""策略参数加载与通用求值器。

- 策略参数全部来自 strategy_params.json（env STRATEGY_PARAMS_PATH 可覆盖路径），
  修改配置文件后重跑即生效，无需改代码。
- 提供统一的 tier/bool/set 打分求值与结构化条件求值，
  规则引擎（scoring.py / classifier.py）只消费这里的原语。
"""
import json
import os
from pathlib import Path
from typing import Optional

_DEFAULT_PATH = Path(__file__).resolve().parent / "strategy_params.json"
_cache = {"path": None, "mtime": None, "params": None}


def load_params(path: Optional[str] = None, refresh: bool = False) -> dict:
    """加载策略参数（按 mtime 缓存；文件变更自动重载）。"""
    p = Path(path or os.getenv("STRATEGY_PARAMS_PATH") or _DEFAULT_PATH)
    mtime = p.stat().st_mtime
    if not refresh and _cache["params"] is not None \
            and _cache["path"] == str(p) and _cache["mtime"] == mtime:
        return _cache["params"]
    with open(p, encoding="utf-8") as f:
        params = json.load(f)
    _validate(params)
    _cache.update({"path": str(p), "mtime": mtime, "params": params})
    return params


def _validate(p: dict):
    """结构性校验，配置错误在启动时报清楚，而不是跑到一半。"""
    for i, g in enumerate(p["gates"]):
        if g["op"] not in {">", ">=", "<", "<=", "==", "!=", "between"}:
            raise ValueError(f"gates[{i}].op 非法: {g['op']}")
    for item in p["bonus"]:
        if item["type"] not in {"tiers", "bool", "set"}:
            raise ValueError(f"bonus[{item.get('key')}].type 非法")
    for d in p["deductions"]:
        if d["op"] not in {">", ">=", "<", "<=", "==", "!=", "between"}:
            raise ValueError(f"deductions[{d.get('label')}].op 非法")


# ---------- 打分原语 ----------

def get_field(m, field: str):
    return getattr(m, field, None)


def evaluate_tiers(value, tiers, direction: str = "higher",
                   min_value: Optional[float] = None) -> int:
    """有序档位表求值，首个命中的档位生效。

    tiers: [[阈值, 得分], ...]；direction=higher 时按 value>=阈值 降序检查，
    direction=lower 时按 value<=阈值 升序检查。value 为 None 或低于 min_value 返回 0。
    """
    if value is None:
        return 0
    if min_value is not None and value < min_value:
        return 0
    for th, score in tiers:
        hit = (value >= th) if direction == "higher" else (value <= th)
        if hit:
            return score
    return 0


def eval_condition(m, field: str, op: str, value) -> bool:
    """结构化条件求值：字段值为 None 一律不命中。"""
    v = get_field(m, field)
    if v is None:
        return False
    if op == ">":
        return v > value
    if op == ">=":
        return v >= value
    if op == "<":
        return v < value
    if op == "<=":
        return v <= value
    if op == "==":
        return v == value
    if op == "!=":
        return v != value
    if op == "between":
        low, high = value
        return low <= v <= high
    raise ValueError(op)


# ---------- 规则引擎消费的高层接口 ----------

def _exempted(item: dict, m) -> bool:
    """缺失即豁免：净现比（exempt_if 标记项）字段为 None 时，不论 is_bank
    一律不计分也不占 bonus_max 上限（缺失≠0 分；阶段6拍板：行业空银行股不得
    静默压分）。is_bank=True 行级标 na_bank_insurance；否则标 na_field_missing
    （数据缺失，见 snapshot.build_metrics）。FCF覆盖已移除独立评分（阶段6最终
    拍板），exempt_if 仅剩净现比。"""
    if item.get("exempt_if") is None or m is None:
        return False
    # 12-24 裁决：豁免判的是「口径不适用」，不是「字段恰好为空」。银保的净现比算得出来
    # 但不可比，按 is_fi 豁免，13 分不得占分母（否则银保组被系统性压 13 分，103 假分母）。
    if item["exempt_if"] == "is_bank" and getattr(m, "is_fi", False):
        return True
    return get_field(m, item["field"]) is None


def compute_bonus(m, params: dict) -> dict:
    """按 bonus 配置逐项打分，返回 {标签: 得分}。"""
    detail = {}
    for item in params["bonus"]:
        if _exempted(item, m):
            continue
        if item["type"] == "tiers":
            s = evaluate_tiers(get_field(m, item["field"]), item["tiers"],
                               item.get("direction", "higher"), item.get("min_value"))
        elif item["type"] == "bool":
            s = item["points"] if get_field(m, item["field"]) else 0
        elif item["type"] == "set":
            v = get_field(m, item["field"])
            s = item["map"].get(v, item["default"]) if v is not None else item["default"]
        else:
            s = 0
        detail[item["label"]] = s
    return detail


def compute_deductions(m, params: dict) -> list:
    """按 deductions 配置求扣分项，返回 [(标签, 分值), ...]。

    同一字段的多条规则互斥（阶段3）：同字段多条命中只取最重一档，防双扣
    （如 div_yoy 的 减息/零增长 区间，未来配置改动也不会双扣）。
    """
    best: dict = {}
    for d in params["deductions"]:
        if d.get("unless") and get_field(m, d["unless"]):
            continue
        if eval_condition(m, d["field"], d["op"], d["value"]):
            field = d["field"]
            if field not in best or d["points"] < best[field][1]:
                best[field] = (d["label"], d["points"])
    return [(label, points) for label, points in best.values()]


def check_gates(m, params: dict) -> dict:
    """四大门槛：op 支持 between（闭区间）。返回 {标签: 是否达标}。"""
    gates = {}
    for g in params["gates"]:
        if g["op"] == "between":
            low, high = g["value"]
            gates[g["label"]] = eval_condition(m, g["field"], ">=", low) \
                and eval_condition(m, g["field"], "<=", high)
        else:
            gates[g["label"]] = eval_condition(m, g["field"], g["op"], g["value"])
    return gates


def bonus_max(params: dict, m=None) -> int:
    """加分项总分上限（用于展示与校验）；豁免项（m 提供时）不计入上限。"""
    total = 0
    for item in params["bonus"]:
        if _exempted(item, m):
            continue
        if item["type"] == "tiers":
            total += max(s for _, s in item["tiers"])
        elif item["type"] == "bool":
            total += item["points"]
        elif item["type"] == "set":
            total += max(list(item["map"].values()) + [item["default"]])
    return total
