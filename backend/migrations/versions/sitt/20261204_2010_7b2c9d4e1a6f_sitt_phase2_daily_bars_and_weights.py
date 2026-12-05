"""sitt phase 2 daily bars and adaptive weights

Revision ID: 7b2c9d4e1a6f
Revises: 0e03cb72b6cd
Created: 2026-12-04 14:15:29.708634+00:00

Phase 2 of SITT (ADR 0003): daily OHLC bars for the macro inputs and the
indices (trend, danger zones, CPR/pivots, realised volatility), and the
nightly adaptive weights of the Macro Pressure Index. Market-wide facts with
no tenant or user column.

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: new tables only. The previous release never reads or writes them.
  - Are new indexes created CONCURRENTLY on large tables?
    Not needed: both tables are created empty in this same migration.
  - Does downgrade() actually reverse upgrade()?
    Yes: it drops the two tables (and their constraints), which is the whole
    of what upgrade() added. The data is re-fetchable from Yahoo.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7b2c9d4e1a6f"
down_revision: str | None = "0e03cb72b6cd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sitt_adaptive_weights",
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("weights", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("correlations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("samples", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("driver", sa.String(length=16), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_adaptive_weights")),
        sa.UniqueConstraint("as_of", name=op.f("uq_sitt_adaptive_weights_as_of")),
    )
    op.create_table(
        "sitt_daily_bars",
        sa.Column("series", sa.String(length=16), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_daily_bars")),
        sa.UniqueConstraint("series", "day", name="uq_sitt_daily_bars_series_day"),
    )


def downgrade() -> None:
    op.drop_table("sitt_daily_bars")
    op.drop_table("sitt_adaptive_weights")
