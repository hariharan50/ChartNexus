"""Persisted STRYX calls — the discipline spine and the backtest record.

One row per call STRYX issues, whatever the status: LIVE, NO TRADE or WATCHING.
Two jobs:

1. *Enforce the daily cap.* Counting today's ``status = 'LIVE'`` rows for a tenant
   is how the hard "max 2 LIVE calls/day" rule is enforced — from the durable
   journal, never trusted to the model's memory.
2. *Backtest STRYX's hit-rate later,* as its own metric separate from HELLA's
   analysis. The full call is kept (entry/stop/targets plus the raw answer) so a
   future grader can reconstruct exactly what was called.

Tenant-scoped: a call belongs to the tenant it was generated for (two tenants can
see different data — one live, one mock — and so get different calls). Entry/stop/
target are stored as free text, not numbers, because STRYX quotes zones
("23,050-23,080") and contracts ("23100 CE"), not bare prices.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from chartnexus.infrastructure.persistence.postgresql.base import (
    Base,
    TenantScopedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class StryxCallRecord(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "stryx_calls"

    # The question that prompted the scan — context for a later backtest.
    question: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str] = mapped_column(String(10), nullable=False)
    instrument: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_style: Mapped[str | None] = mapped_column(String(32), nullable=True)

    entry: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stop: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target1: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target2: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The full text STRYX emitted, so a grader can reconstruct the call verbatim.
    raw_answer: Mapped[str] = mapped_column(Text, nullable=False)
    # Whether the read behind the call was live or mock data.
    source: Mapped[str] = mapped_column(String(8), nullable=False)

    # -- outcome tracking (2026-12-07) ---------------------------------------
    # The underlying symbol, direction and numeric levels parsed at append time,
    # so a grader can walk the bars without re-reading free text. Null for NO
    # TRADE / WATCHING, and for older rows.
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    entry_low: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    entry_high: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    stop_level: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    target1_level: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    target2_level: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # The setup scan's confluence for the call's direction, as STRYX quoted it.
    score: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    # What the market then did; null until graded.
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)
    outcome_points: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    mfe_points: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    mae_points: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "ix_stryx_calls_lookup",
            "tenant_id",
            "created_at",
        ),
        CheckConstraint("status in ('LIVE', 'NO_TRADE', 'WATCHING')", name="status_known"),
        CheckConstraint("source in ('live', 'mock')", name="source_known"),
        CheckConstraint("direction in ('long', 'short')", name="direction_known"),
        CheckConstraint(
            "outcome in ('target2', 'target1', 'stop', 'not_triggered', 'expired')",
            name="outcome_known",
        ),
    )
