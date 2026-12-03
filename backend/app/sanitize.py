# -*- coding: utf-8 -*-
"""数据写入统一清洗层（写入门禁）：源脏值在进校验、落盘前规范化，杜绝复发。

规范（docs/数据写入规范.md 的机械实现，四条铁律）：
1. 布尔占位（false/true）→ null：布尔会被 to_numeric 静默转成 0/1，比 NaN 更毒；
2. 百分号字符串 '6.16%' → 6.16：仅限列名含百分比语义（收益率/利率/比率/增速/增长/
   占比/比例/毛利/利润率）的列，普通数字串原样保留；
3. 中文单位 '609.28万'/'1.06亿' → 元：同列混用万/亿无法做数值运算，统一换算成元；
4. 空串/'--'/'nan'/'None' → null：占位符不算数据。

kline/pb_hist 数值列本来就是 float，本层为零操作；每次清洗的条数打日志留痕。
本层幂等：清洗过的数据再走一遍结果不变。
"""
import logging
import re
from typing import Tuple

import pandas as pd

log = logging.getLogger(__name__)

# 列名含这些子串 = 百分比语义列，'x%' 字符串才剥 %
PCT_HINTS = ("收益率", "利润率", "负债率", "利率", "比率", "增速", "增长", "占比", "比例", "毛利", "股息率")

# 占位符（不算数据）
_PLACEHOLDERS = {"", "--", "-", "nan", "none", "null", "na"}

# 中文单位数字：'609.28万' / '1.06亿'
_CN_UNIT = re.compile(r"^(-?[\d.,]+)\s*([万亿])$")


def _cn_unit_to_yuan(s: str):
    """'609.28万' → 6092800.0；'1.06亿' → 106000000.0；非中文单位数字返回 None。"""
    m = _CN_UNIT.match(s)
    if not m:
        return None
    try:
        num = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return round(num * (1e4 if m.group(2) == "万" else 1e8), 4)



def _clean_cell(v, is_pct_col: bool):
    """清洗单个值，返回 (新值, 是否被改动)。"""
    # 铁律1：布尔占位 → null
    if isinstance(v, bool):
        return None, True
    if not isinstance(v, str):
        return v, False
    s = v.strip()
    # 铁律4：占位符 → null
    if s.lower() in _PLACEHOLDERS:
        return None, True
    # 铁律2：百分号字符串 → 数字（仅限百分比语义列）
    if is_pct_col and s.endswith("%"):
        s = s[:-1].strip()
        try:
            return float(s), True
        except ValueError:
            return s, True
    # 铁律3：中文单位 → 元
    unit = _cn_unit_to_yuan(s)
    if unit is not None:
        return unit, True
    return v, False


def sanitize_df(df: pd.DataFrame) -> Tuple[pd.DataFrame, dict]:
    """写入门禁：布尔/百分号/中文单位/空占位统一规范化。

    返回 (清洗后的 df, 统计 {列名: 清洗条数})；df 为空原样返回。
    """
    if df is None or df.empty:
        return df, {}
    df = df.copy()
    stats: dict = {}
    for col in df.columns:
        is_pct = any(h in str(col) for h in PCT_HINTS)
        cells = df[col].map(lambda v: _clean_cell(v, is_pct))
        n_changed = sum(1 for t in cells if t[1])
        if n_changed:
            df[col] = cells.map(lambda t: t[0])
            stats[str(col)] = n_changed
    return df, stats
