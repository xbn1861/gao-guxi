# -*- coding: utf-8 -*-
"""行业映射修复（12-03 拍板）：名称兜底 + 条目数门禁。"""
from app.snapshot import _fi_hit
from app.fetcher import _industry_map_gate, INDUSTRY_MAP_MIN_ENTRIES


def test_fi_hit_by_industry():
    assert _fi_hit("银行", "某公司")
    assert _fi_hit("保险", "某公司")
    assert _fi_hit("货币金融服务", "某公司")
    assert not _fi_hit("白酒", "某公司")


def test_fi_hit_name_fallback_when_industry_missing():
    # 行业映射缺失（industry空）时名称兜底——银保豁免不因映射失败失效
    assert _fi_hit("", "招商银行")
    assert _fi_hit("", "新华保险")
    assert _fi_hit("", "平安人寿")
    assert not _fi_hit("", "贵州茅台")
    assert not _fi_hit("", "")


def test_industry_map_gate():
    # 半截残片（<1000条）不得落盘、视为无效
    assert not _industry_map_gate({})
    assert not _industry_map_gate({str(i): "x" for i in range(50)})
    assert _industry_map_gate({str(i): "x" for i in range(INDUSTRY_MAP_MIN_ENTRIES)})
