"""SITT tables: bars, day records, readings, daily bars, weights, chains, flows, events, headlines, scores, runs.

Market-wide facts with no tenant column: SITT is single-user (ADR 0003) and a
price is the same fact for everyone. Timestamps are UTC; IST is applied at the
edges.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from chartnexus.infrastructure.persistence.postgresql.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class SittBarRecord(UUIDPrimaryKeyMixin, Base):
    """One 1-minute bar. Backfilled from Kite history (Phase 5) and kept live."""

    __tablename__ = "sitt_bars_1m"

    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    oi: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (UniqueConstraint("symbol", "ts", name="uq_sitt_bars_1m_symbol_ts"),)


class SittMacroReadingRecord(UUIDPrimaryKeyMixin, Base):
    """One macro/global reading from one sweep."""

    __tablename__ = "sitt_macro_readings"

    indicator: Mapped[str] = mapped_column(String(16), nullable=False)
    #: Timestamp of the newest data point behind the reading, not of the sweep.
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    chg_since_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(4), nullable=False)
    zscore: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("indicator", "ts", "source", name="uq_sitt_macro_readings_point"),
        Index("ix_sitt_macro_readings_indicator_ts", "indicator", "ts"),
    )


class SittModuleScoreRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One engine output for one slot of one session."""

    __tablename__ = "sitt_module_scores"

    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    run_slot: Mapped[str] = mapped_column(String(32), nullable=False)
    underlying: Mapped[str] = mapped_column(String(16), nullable=False)
    module: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    label: Mapped[str] = mapped_column(String(48), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False)
    data_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "trade_date",
            "run_slot",
            "underlying",
            "module",
            name="uq_sitt_module_scores_run",
        ),
        Index("ix_sitt_module_scores_trade_date", "trade_date"),
    )


class SittJobRunRecord(UUIDPrimaryKeyMixin, Base):
    """Audit of every scheduled slot run."""

    __tablename__ = "sitt_job_runs"

    job: Mapped[str] = mapped_column(String(32), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: running / ok / failed
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    __table_args__ = (Index("ix_sitt_job_runs_trade_date_job", "trade_date", "job"),)


class SittDailyBarRecord(UUIDPrimaryKeyMixin, Base):
    """One daily OHLC bar of a macro input or an index (Phase 2)."""

    __tablename__ = "sitt_daily_bars"

    series: Mapped[str] = mapped_column(String(16), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (UniqueConstraint("series", "day", name="uq_sitt_daily_bars_series_day"),)


class SittAdaptiveWeightsRecord(UUIDPrimaryKeyMixin, Base):
    """One night's MPI weights (Phase 2). Used from ``as_of`` onwards."""

    __tablename__ = "sitt_adaptive_weights"

    as_of: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    weights: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    correlations: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    samples: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    driver: Mapped[str | None] = mapped_column(String(16), nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SittChainSnapRecord(UUIDPrimaryKeyMixin, Base):
    """One captured option chain (Phase 3). Live only: simulated chains are never stored."""

    __tablename__ = "sitt_chain_snaps"

    underlying: Mapped[str] = mapped_column(String(16), nullable=False)
    #: "near" or "monthly".
    role: Mapped[str] = mapped_column(String(8), nullable=False)
    expiry: Mapped[date] = mapped_column(Date, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    spot: Mapped[float] = mapped_column(Float, nullable=False)
    future: Mapped[float | None] = mapped_column(Float, nullable=True)
    lot_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    #: ``[[strike, side, oi, oi_change, ltp, iv, volume], ...]``: compact on purpose.
    legs: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "underlying", "role", "expiry", "captured_at", name="uq_sitt_chain_snaps_capture"
        ),
        Index("ix_sitt_chain_snaps_lookup", "underlying", "role", "captured_at"),
    )


class SittFlowRecord(UUIDPrimaryKeyMixin, Base):
    """Institutional flows per session (Phase 4): FII/DII cash, FII positions."""

    __tablename__ = "sitt_flows"

    session: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    #: Rupees crore, net = buy - sell.
    fii_cash: Mapped[float | None] = mapped_column(Float, nullable=True)
    dii_cash: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: Contracts, from the participant-wise OI file.
    fii_fut_long: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fii_fut_short: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fii_call_long: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fii_call_short: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fii_put_long: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fii_put_short: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SittEventRecord(UUIDPrimaryKeyMixin, Base):
    """Calendar events (Phase 4): releases, policy, results, owner entries."""

    __tablename__ = "sitt_events"

    day: Mapped[date] = mapped_column(Date, nullable=False)
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(8), nullable=False)
    impact: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    #: "forexfactory", "nse" or "owner".
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    symbol: Mapped[str | None] = mapped_column(String(24), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (Index("ix_sitt_events_day", "day"), Index("ix_sitt_events_source", "source"))


class SittHeadlineRecord(UUIDPrimaryKeyMixin, Base):
    """RSS headlines and their scores (Phase 4)."""

    __tablename__ = "sitt_headlines"

    key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    link: Mapped[str] = mapped_column(String(600), nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    impact: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    direction: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    scorer: Mapped[str | None] = mapped_column(String(12), nullable=True)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_sitt_headlines_published_at", "published_at"),)


class SittDayRecordRecord(UUIDPrimaryKeyMixin, Base):
    """One session computed from its 1-minute bars (Phase 5): profile, label, gap fills."""

    __tablename__ = "sitt_day_records"

    underlying: Mapped[str] = mapped_column(String(16), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    prev_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    ib_high: Mapped[float] = mapped_column(Float, nullable=False)
    ib_low: Mapped[float] = mapped_column(Float, nullable=False)
    poc: Mapped[float] = mapped_column(Float, nullable=False)
    vah: Mapped[float] = mapped_column(Float, nullable=False)
    val: Mapped[float] = mapped_column(Float, nullable=False)
    shape: Mapped[str] = mapped_column(String(8), nullable=False)
    label: Mapped[str] = mapped_column(String(8), nullable=False)
    prev_vix: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpr_width_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    expiry: Mapped[bool] = mapped_column(Boolean, nullable=False)
    filled_1030: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    filled_close: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    bars: Mapped[int] = mapped_column(BigInteger, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("underlying", "day", name="uq_sitt_day_records_underlying_day"),
    )
