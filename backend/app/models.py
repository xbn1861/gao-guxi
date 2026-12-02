# -*- coding: utf-8 -*-
"""SQLAlchemy ORM 模型，与 docs/04-数据库重构与回测设计.md 的 DDL 对应。

第二阶段升级：
- daily_snapshot 更名为 daily_snapshots（回测基础表）；
- 新增 pb_percentile / div_gap_count / no_recent_dividend / fake_high_yield /
  cashflow_bad / alert / bonus_max 列，支撑防价值陷阱因子与回测查询。
"""
from sqlalchemy import (JSON, BigInteger, Boolean, Date, Numeric, SmallInteger,
                        String, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class StockBasic(Base):
    __tablename__ = "stock_basic"
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    exchange: Mapped[str] = mapped_column(String(4))
    industry: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_csoe: Mapped[bool] = mapped_column(Boolean, default=False)          # 国
    is_regional_bank: Mapped[bool] = mapped_column(Boolean, default=False)  # 区
    list_date: Mapped[Date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DailyQuote(Base):
    __tablename__ = "daily_quote"
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    trade_date: Mapped[Date] = mapped_column(Date, primary_key=True)
    open: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    high: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    low: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    close: Mapped[float] = mapped_column(Numeric(10, 3))
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    turnover_rate: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    pe_ttm: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    pb: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    total_mv: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)


class FinancialReport(Base):
    __tablename__ = "financial_report"
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    report_date: Mapped[Date] = mapped_column(Date, primary_key=True)
    revenue: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    net_profit: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    np_yoy: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    roe: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    roe_3y_avg: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    debt_ratio: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    ocf: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    fcf: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    ocf_to_np: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    fcf_cover: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)


class DividendRecord(Base):
    __tablename__ = "dividend_record"
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    ex_date: Mapped[Date] = mapped_column(Date, primary_key=True)
    report_year: Mapped[str] = mapped_column(String(9))     # '2024FY'
    div_per_share: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    total_div: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    payout_ratio: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    div_yoy: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)


class DailySnapshot(Base):
    """每日计算快照（回测基础表）。

    回测示例：查任意历史交易日入池标的的持有收益，只需
    daily_snapshots（当日指标/分数/池别）JOIN daily_quote（后续价格）。
    """
    __tablename__ = "daily_snapshots"
    trade_date: Mapped[Date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(30), nullable=True)
    close: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    pb: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    pe: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    turnover: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    dividend_yield: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    spread: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    price_position: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    roe_3y: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    debt_ratio: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    div_yoy: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    np_yoy: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    payout_ratio: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    pb_percentile: Mapped[float | None] = mapped_column(Numeric(6, 4), nullable=True)
    div_gap_count: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    no_recent_dividend: Mapped[bool] = mapped_column(Boolean, default=False)
    fake_high_yield: Mapped[bool] = mapped_column(Boolean, default=False)
    cashflow_bad: Mapped[bool] = mapped_column(Boolean, default=False)
    tags: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    gates: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    gate_fail_cnt: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_total: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    bonus_max: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    alert: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pool: Mapped[str | None] = mapped_column(String(16), nullable=True)
    position_advice: Mapped[str | None] = mapped_column(String(32), nullable=True)


def init_db():
    Base.metadata.create_all(engine)
