# -*- coding: utf-8 -*-
"""阶段6 bonus_max 分组化方案验证：103/78 实测断言（方案文档配套）。

跑法（backend 目录）：./.venv/bin/python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.params import bonus_max, load_params  # noqa: E402
from app.scoring import Metrics, total_score  # noqa: E402

PARAMS = load_params(refresh=True)


def _gonghang():
    return Metrics(symbol="601398", name="工商银行", industry="银行", is_bank=True,
                   close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                   sustainable_yield=5.0, yield_basis="median_3y",
                   coverage_ocf=1.2, coverage_fcf=0.8, roe_3y=11.5, div_yoy=8,
                   payout_ratio=30, pb_percentile=0.08, price_position=35, np_yoy=2)


def test_global_bonus_max_103():
    # 全局加分上限 103（阶段6口径统一：无基础分，total=加分合计−扣分）
    assert bonus_max(PARAMS) == 103


def test_bank_grouped_bonus_max_78():
    # 银保组剔除 FCF覆盖12+净现比13 → 78（bonus_max(params, m) 已支持）
    assert bonus_max(PARAMS, m=_gonghang()) == 78


def test_bank_total_57_after_repeal():
    # 撤豁免后工行样本总分 57（覆盖稳定性同口径计分，含 6 分）
    assert total_score(_gonghang(), PARAMS)["total"] == 57


def test_grouped_normalization():
    # 组内归一化分 = 总分 / 组内 bonus_max = 57/78 ≈ 73.1%
    score = total_score(_gonghang(), PARAMS)["total"]
    grouped_bonus_max = bonus_max(PARAMS, m=_gonghang())
    assert abs(score / grouped_bonus_max - 57 / 78) < 1e-9


def test_grouped_na_rule_denominator_72():
    # 分组化 na 规则（方案文档四B）：覆盖稳定性缺失 → 分母 78−6=72，
    # 缺失≠0分在分组化下不失效（逐股分母 = bonus_max(params,m) − 缺失项上限）
    m = _gonghang()
    base = bonus_max(PARAMS, m=m)          # 78（剔 FCF覆盖12+净现比13）
    coverage_stability_points = int(PARAMS.get("coverage_stability", {}).get("points", 6))
    denominator_when_na = base - coverage_stability_points
    assert denominator_when_na == 72


def test_diversified_finance_not_exempt():
    # 多元化金融：is_bank=False（行业名不含"银行/保险/货币金融服务"）→
    # FCF/净现比可得（不缺失）→ 不剔除、正常计分，分母 103 不误伤
    m = Metrics(symbol="600000", name="多元金融", industry="多元化金融",
                close=10.0, pb=0.8, dividend_yield=5.5, cont_div_years=12,
                sustainable_yield=4.5, yield_basis="median_3y",
                coverage_ocf=1.3, coverage_fcf=1.1, fcf_cover=1.2, ocf_to_np=1.5,
                roe_3y=12.0, div_yoy=5, payout_ratio=50, np_yoy=3)
    assert m.is_bank is not True
    assert bonus_max(PARAMS, m=m) == 103


def test_demo_rows_bonus_max_group():
    # demo/preview 路径（seed_demo）与 build_snapshot 同步：输出行含 bonus_max_group，
    # 逐股分母按数据可得性：工行/江苏银行 fcf 缺失 → 91；神华 fcf/ocf 双缺失 → 78；
    # 假高息/无分红示范双缺失 → 78。缺失一律剔除（不论 is_bank，缺失≠0分）
    from seed_demo import demo_rows
    rows = demo_rows(PARAMS)
    assert rows, "demo_rows 不应为空"
    by_name = {r["name"]: r["bonus_max_group"] for r in rows}
    assert by_name["工商银行"] == 91   # fcf 缺失豁免12，净现比计入
    assert by_name["江苏银行"] == 91
    assert by_name["中国神华"] == 91   # fcf 缺失豁免12
    assert by_name["假高息示范"] == 78  # fcf/ocf 双缺失 → 剔25
    assert all(r["bonus_max_group"] in (91, 78, 103) for r in rows)


def test_inject_bank_sample_78():
    # preview --inject-bank-sample：注入银保验证样本（fcf_cover/净现比均可得）
    # → bonus_max_group=78 分支在 preview 路径可验证
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from preview_cache import inject_bank_sample
    rows = inject_bank_sample([{"symbol": "X", "name": "模板", "score_total": 1,
                                "bonus_max_group": 103}], PARAMS)
    assert len(rows) == 2
    assert rows[-1]["name"] == "银保分母验证(注入)"
    assert rows[-1]["bonus_max_group"] == 78  # 银保：FCF覆盖12+净现比13均剔除


def test_bank_denominator_per_stock_two_scenarios():
    # 逐股分母裁决（"确实算不出才剔除"）：两场景并存、逐股决定，不写死 78
    # 场景1 真实银行：fcf_cover=None（缓存实测，如平安银行）、净现比可得 → 剔12 → 分母91
    m_real = Metrics(symbol="000001", name="平安银行", industry="银行", is_bank=True,
                     close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                     sustainable_yield=5.0, yield_basis="median_3y",
                     coverage_ocf=1.2, coverage_fcf=None, ocf_to_np=8.37,
                     roe_3y=11.5, div_yoy=8, payout_ratio=30, np_yoy=2)
    assert bonus_max(PARAMS, m=m_real) == 91
    # 场景2 构造样本：fcf_cover=0.8 可得 → 剔12+净现比13 → 分母78
    m_cons = Metrics(symbol="601398", name="工商银行", industry="银行", is_bank=True,
                     close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                     sustainable_yield=5.0, yield_basis="median_3y",
                     coverage_ocf=1.2, coverage_fcf=0.8, roe_3y=11.5, div_yoy=8,
                     payout_ratio=30, np_yoy=2)
    assert bonus_max(PARAMS, m=m_cons) == 78


def test_industry_unknown_mark():
    # 行业映射恢复前，行业空的真银行被当非银保（FCF=None 占分母给0分、无na标记）——
    # 行级 industry_unknown/possible_bank_insurance 仅标记提示，不改计分
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
    from build_static import row_to_dict
    row = row_to_dict({"symbol": "600036", "name": "招商银行", "industry": ""})
    assert row["industry_unknown"] is True
    assert row["possible_bank_insurance"] is True
    row2 = row_to_dict({"symbol": "600519", "name": "贵州茅台", "industry": "白酒"})
    assert row2["industry_unknown"] is False
    assert row2["possible_bank_insurance"] is False
    # 行业空但名称非银行/保险 → 只标 industry_unknown
    row3 = row_to_dict({"symbol": "600519", "name": "贵州茅台", "industry": ""})
    assert row3["industry_unknown"] is True
    assert row3["possible_bank_insurance"] is False
    # 名称匹配补漏：人寿/财险/养老/健康险类
    row4 = row_to_dict({"symbol": "601336", "name": "新华人寿", "industry": ""})
    assert row4["possible_bank_insurance"] is True


def test_na_basis_field_missing_vs_bank():
    # 缺失≠0分（阶段6拍板）：FCF/净现比=None 不论 is_bank 一律从 bonus_max 剔除；
    # is_bank=True → na_bank_insurance；非银保缺失 → na_field_missing
    m_real = Metrics(symbol="000001", name="平安银行", industry="银行", is_bank=True,
                     close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                     sustainable_yield=5.0, yield_basis="median_3y",
                     coverage_ocf=1.2, coverage_fcf=None, ocf_to_np=8.37,
                     roe_3y=11.5, div_yoy=8, payout_ratio=30, np_yoy=2)
    assert bonus_max(PARAMS, m=m_real) == 91
    m_missing = Metrics(symbol="B", name="某股", industry="", is_bank=False,
                        close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                        sustainable_yield=5.0, yield_basis="median_3y",
                        coverage_ocf=1.2, coverage_fcf=None, ocf_to_np=8.37,
                        roe_3y=11.5, div_yoy=8, payout_ratio=30, np_yoy=2)
    assert bonus_max(PARAMS, m=m_missing) == 91  # 行业空+FCF=None → 剔12（不再占分母）
    m_both = Metrics(symbol="C", name="某股", industry="", is_bank=False,
                     close=5.0, pb=0.6, dividend_yield=6.5, cont_div_years=12,
                     sustainable_yield=5.0, yield_basis="median_3y",
                     coverage_ocf=1.2, coverage_fcf=None, ocf_to_np=None,
                     roe_3y=11.5, div_yoy=8, payout_ratio=30, np_yoy=2)
    assert bonus_max(PARAMS, m=m_both) == 78  # 双缺失 → 剔12+13


def test_na_basis_marks_in_snapshot():
    # 行级 na 标记：真银行缓存（000001）→ 行业名判定；
    # 映射兜底后（拍板 b）ASSIGN_DIVIDEND_PORFIT 可得 → FCF=17.02、不标 na
    import pandas as pd
    from app.snapshot import build_metrics
    now = pd.Timestamp.now()
    r = pd.Series({"symbol": "000001", "name": "平安银行", "industry": "",
                   "close": 5.0, "pb": 0.6, "pe": 5.0, "turnover": 1.0})
    m = build_metrics(r, now, PARAMS)
    assert m.fcf_cover == 17.02                       # DIV_PAY 缺失回退生效
    assert m.fcf_cover_basis is None                  # 数据齐全不标 na
    m_bank = build_metrics(pd.Series({**r, "industry": "银行"}), now, PARAMS)
    assert m_bank.fcf_cover_basis == "na_bank_insurance"  # 银保（语义豁免）


def test_div_total_by_record_date():
    # 阶段6拍板：分红按股权登记日截取——"入表前报告期、入表后登记日"的分红
    # 必须计入（旧报告期口径会漏）；登记日缺失回退报告期；不重复计算
    from review_history import _div_total
    rows = [
        {"报告期": "2025-12-31", "股权登记日": "2026-07-10",
         "现金分红-现金分红比例": 0.5},   # 入表后登记日 → 计入
        {"报告期": "2024-12-31", "股权登记日": "2025-07-10",
         "现金分红-现金分红比例": 0.4},   # 入表前登记日 → 排除
        {"报告期": "2026-06-30", "股权登记日": None,
         "现金分红-现金分红比例": 0.3},   # 登记日缺失 → 回退报告期（2026-06-30 < 入表日）排除
    ]
    assert _div_total(rows, "2026-01-01") == 0.8   # 0.5(登记日2026-07) + 0.3(回退报告期2026-06)
    assert _div_total(rows, "2026-07-01") == 0.5
    assert _div_total(rows, "2027-01-01") == 0.0
