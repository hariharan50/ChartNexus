"""sitt phase 5 day records

Revision ID: 3d7b1e5f2c84
Revises: 9a4f6c2e8b13
Created: 2026-12-05 03:30:00.000000+00:00

Phase 5 of SITT (ADR 0003): one row per index session computed from its
1-minute bars (time-at-price profile, initial balance, day label, gap fills,
the features the Day-Type Predictor matches on). The bars themselves go in
``sitt_bars_1m``, created in Phase 1. Market-wide, no tenant or user column.

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: one new table. The previous release never reads or writes it.
  - Are new indexes created CONCURRENTLY on large tables?
    Not needed: the table is created empty in this same migration.
  - Does downgrade() actually reverse upgrade()?
    Yes: it drops the table, which is the whole of what upgrade() added. The
    rows are recomputed from the stored bars with `chartnexus-sitt rebuild-days`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3d7b1e5f2c84"
down_revision: str | None = "9a4f6c2e8b13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sitt_day_records",
        sa.Column("underlying", sa.String(length=16), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("prev_close", sa.Float(), nullable=True),
        sa.Column("ib_high", sa.Float(), nullable=False),
        sa.Column("ib_low", sa.Float(), nullable=False),
        sa.Column("poc", sa.Float(), nullable=False),
        sa.Column("vah", sa.Float(), nullable=False),
        sa.Column("val", sa.Float(), nullable=False),
        sa.Column("shape", sa.String(length=8), nullable=False),
        sa.Column("label", sa.String(length=8), nullable=False),
        sa.Column("prev_vix", sa.Float(), nullable=True),
        sa.Column("cpr_width_pct", sa.Float(), nullable=True),
        sa.Column("expiry", sa.Boolean(), nullable=False),
        sa.Column("filled_1030", sa.Boolean(), nullable=True),
        sa.Column("filled_close", sa.Boolean(), nullable=True),
        sa.Column("bars", sa.BigInteger(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_day_records")),
        sa.UniqueConstraint("underlying", "day", name="uq_sitt_day_records_underlying_day"),
    )


def downgrade() -> None:
    op.drop_table("sitt_day_records")
