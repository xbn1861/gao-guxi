"""覆盖倍数取数口径：分红支出回退链（12-24）"""


def test_coverage_metrics_div_fallback():
    """东财现金流缓存无 DIV_PAY 列：必须回退 ASSIGN_DIVIDEND_PORFIT，否则覆盖倍数恒 None。"""
    import pandas as pd
    from app.cleaner import coverage_metrics_3y

    df = pd.DataFrame([
        {"REPORT_DATE": "2024-12-31", "NETCASH_OPERATE": 30e8, "CONSTRUCT_LONG_ASSET": 5e8,
         "ASSIGN_DIVIDEND_PORFIT": 10e8},
        {"REPORT_DATE": "2025-12-31", "NETCASH_OPERATE": 33e8, "CONSTRUCT_LONG_ASSET": 6e8,
         "ASSIGN_DIVIDEND_PORFIT": 11e8},
        {"REPORT_DATE": "2026-12-31", "NETCASH_OPERATE": 36e8, "CONSTRUCT_LONG_ASSET": 7e8,
         "ASSIGN_DIVIDEND_PORFIT": 12e8},
    ])
    ocf_med, fcf_med, div_med = coverage_metrics_3y(df)
    assert div_med == 11e8, div_med          # 中位数取自 ASSIGN_DIVIDEND_PORFIT
    assert ocf_med == 33e8
    assert round(ocf_med / div_med, 2) == 3.0


def test_coverage_uses_annual_rows_only():
    """东财现金流是季度累计值：必须只取年报（12-31），否则 Q1/Q2/Q3 混比失真。"""
    import pandas as pd
    from app.cleaner import coverage_metrics_3y

    df = pd.DataFrame([
        {"REPORT_DATE": "2024-12-31", "NETCASH_OPERATE": 20e8, "CONSTRUCT_LONG_ASSET": 2e8,
         "ASSIGN_DIVIDEND_PORFIT": 10e8},
        {"REPORT_DATE": "2025-12-31", "NETCASH_OPERATE": 22e8, "CONSTRUCT_LONG_ASSET": 2e8,
         "ASSIGN_DIVIDEND_PORFIT": 11e8},
        {"REPORT_DATE": "2026-03-31", "NETCASH_OPERATE": -4e8, "CONSTRUCT_LONG_ASSET": 0.5e8,
         "ASSIGN_DIVIDEND_PORFIT": 0.05e8},
        {"REPORT_DATE": "2026-06-30", "NETCASH_OPERATE": -3e8, "CONSTRUCT_LONG_ASSET": 1e8,
         "ASSIGN_DIVIDEND_PORFIT": 12e8},
        {"REPORT_DATE": "2026-09-30", "NETCASH_OPERATE": -5e8, "CONSTRUCT_LONG_ASSET": 1.5e8,
         "ASSIGN_DIVIDEND_PORFIT": 13e8},
    ])
    ocf_med, _fcf, div_med = coverage_metrics_3y(df)
    assert ocf_med == 21e8, ocf_med      # 只含两年报（20/22 亿）中位
    assert div_med == 10.5e8, div_med    # 10/11 亿中位，季度行不得进入
    assert round(ocf_med / div_med, 2) == 2.0
