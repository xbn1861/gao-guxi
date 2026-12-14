# -*- coding: utf-8 -*-
"""行业映射手工兜底表机械门禁（12-14 加）。

背景：东财 clist f100 / THS / TickFlow 三个源都覆盖不全（实测 544 只候选里
80 只没有行业映射），表内股一旦命中就会被判 industry_unknown：行业列空白、
排名退化为 overall_fallback、稀缺行业加分拿不到。这类个股靠人工核实入
INDUSTRY_MAP_PATCH 兜底，本测试锁住三件事：

1. 兜底表能并进映射（缺失条目被补上）；
2. 源已给出行业时不被兜底表覆盖（源更权威，防手工值污染全市场口径）；
3. 兜底表不会把条目数门禁撑破成「伪造全量」（patch 极小、且门禁只认源数据）。

另一个隐性回归：补丁必须同时作用于「落盘前」和「读缓存返回前」，否则次日
源刷新会把补丁覆盖掉——曾出现修完当天正确、第二天又空的情况。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import fetcher  # noqa: E402


def test_patch_fills_missing_symbol():
    m = {"600036": "银行"}
    out = fetcher._industry_map_apply_patch(m)
    for code, name in fetcher.INDUSTRY_MAP_PATCH.items():
        assert out[code] == name
    assert out["600036"] == "银行"


def test_patch_does_not_override_source():
    code = next(iter(fetcher.INDUSTRY_MAP_PATCH))
    src = {code: "源给的行业"}
    out = fetcher._industry_map_apply_patch(src)
    assert out[code] == "源给的行业"


def test_patch_does_not_mutate_input():
    m = {}
    fetcher._industry_map_apply_patch(m)
    assert m == {}


def test_patch_small():
    # 兜底表只收人工核实条目，规模一大就说明该修源而不是堆补丁
    assert 0 < len(fetcher.INDUSTRY_MAP_PATCH) <= 30


def test_patch_survives_gate_rejection():
    """源全失败（返回空映射）时也要能拿到兜底行业，而不是整列空白。"""
    out = fetcher._industry_map_apply_patch({})
    assert set(out) == set(fetcher.INDUSTRY_MAP_PATCH)


def test_regression_guard_keeps_big_old_map():
    """残片映射（条目数仍过 1000 门禁但不含银行等板块）不得覆盖全量旧缓存。"""
    old = {f"{i:06d}": "某行业" for i in range(4500)}
    new = {f"{i:06d}": "某行业" for i in range(3800)}   # 84%，等同 12-14 实测回退
    assert fetcher._industry_map_is_regression(new, old) is True


def test_regression_guard_allows_growth_and_small_drift():
    old = {f"{i:06d}": "某行业" for i in range(4500)}
    bigger = {f"{i:06d}": "某行业" for i in range(4600)}
    assert fetcher._industry_map_is_regression(bigger, old) is False
    almost = {f"{i:06d}": "某行业" for i in range(4400)}   # 97.8%，正常波动放行
    assert fetcher._industry_map_is_regression(almost, old) is False


def test_regression_guard_no_old_cache_never_blocks():
    assert fetcher._industry_map_is_regression({"600036": "银行"}, {}) is False
    assert fetcher._industry_map_is_regression({}, {"600036": "银行"}) is False

