# -*- coding: utf-8 -*-
"""阶段2位置口径回归测试：口径参数化/低分位条件化/缺失降级。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.classifier import position_advice  # noqa: E402
from app.params import load_params  # noqa: E402
from app.scoring import pb_percentile_bonus  # noqa: E402

PARAMS = load_params(refresh=True)
POINTS = PARAMS.get("pb_percentile", {}).get("points", 5)


def _m(**kw):
    from app.scoring import Metrics
    base = dict(symbol="000000", name="测试", industry="", close=10.0,
                pb_percentile=0.05, roe_3y=12.0, div_yoy=5.0, coverage_ocf=1.2)
    base.update(kw)
    return Metrics(**base)


def test_position_basis_param():
    # 口径参数化：买点=价格历史分位，写入 params 与注释
    pos = PARAMS.get("position", {})
    assert pos.get("position_basis") == "price_position"
    assert "pb_percentile" in pos.get("position_basis_note", "")


def test_bonus_given_when_fundamentals_sound():
    # 低分位 + 基本面未恶化（ROE≥10 ∩ 分红未降 ∩ 覆盖≥1）→ 加分
    assert pb_percentile_bonus(_m(), PARAMS) == POINTS


def test_bonus_denied_when_roe_worse():
    # ROE 低于阈值 → 低分位不加分（不得单独视为安全边际）
    assert pb_percentile_bonus(_m(roe_3y=5.0), PARAMS) == 0
    assert pb_percentile_bonus(_m(roe_3y=None), PARAMS) == 0


def test_bonus_denied_when_dividend_cut():
    # 分红下降 → 不加分
    assert pb_percentile_bonus(_m(div_yoy=-20.0), PARAMS) == 0


def test_bonus_denied_when_coverage_broken():
    # 覆盖失守（有值且 <1.0）→ 不加分
    assert pb_percentile_bonus(_m(coverage_ocf=None, coverage_fcf=0.5), PARAMS) == 0


def test_position_missing_degrades():
    # 位置缺失 → 降级为不参与：0 分不报错（缺失不当失败、不抛异常）
    assert pb_percentile_bonus(_m(pb_percentile=None), PARAMS) == 0


def test_require_fundamentals_switch_off():
    # 开关关闭 → 保留旧行为（不加基本面条件）
    import copy
    p = copy.deepcopy(PARAMS)
    p["position"]["position_require_fundamentals"] = False
    assert pb_percentile_bonus(_m(roe_3y=5.0), p) == POINTS


def test_position_advice_missing_pos_no_error():
    # 位置缺失时建议降级不报错
    assert position_advice("攒股池", None, PARAMS) == "持有观察"
