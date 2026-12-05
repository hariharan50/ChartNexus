"""sitt phase 3 option chain snapshots

Revision ID: 5c1e8f3a9d27
Revises: 7b2c9d4e1a6f
Created: 2026-12-04 14:50:00.000000+00:00

Phase 3 of SITT (ADR 0003): captured NIFTY / SENSEX option chains (near and
monthly expiry) for the Gamma Map and the chain side of the Volatility Lab.
Live captures only; market-wide facts with no tenant or user column.

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: one new table. The previous release never reads or writes it.
  - Are new indexes created CONCURRENTLY on large tables?
    Not needed: the table is created empty in this same migration.
  - Does downgrade() actually reverse upgrade()?
    Yes: it drops the table (with its index and constraint), which is the
    whole of what upgrade() added. Past chains cannot be re-fetched, so take
    a backup first if the captures matter.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5c1e8f3a9d27"
down_revision: str | None = "7b2c9d4e1a6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sitt_chain_snaps",
        sa.Column("underlying", sa.String(length=16), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("expiry", sa.Date(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("spot", sa.Float(), nullable=False),
        sa.Column("future", sa.Float(), nullable=True),
        sa.Column("lot_size", sa.BigInteger(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("legs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_chain_snaps")),
        sa.UniqueConstraint(
            "underlying",
            "role",
            "expiry",
            "captured_at",
            name="uq_sitt_chain_snaps_capture",
        ),
    )
    op.create_index(
        "ix_sitt_chain_snaps_lookup",
        "sitt_chain_snaps",
        ["underlying", "role", "captured_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_sitt_chain_snaps_lookup", table_name="sitt_chain_snaps")
    op.drop_table("sitt_chain_snaps")
