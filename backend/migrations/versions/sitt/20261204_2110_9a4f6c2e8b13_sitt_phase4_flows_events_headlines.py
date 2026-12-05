"""sitt phase 4 flows, events and headlines

Revision ID: 9a4f6c2e8b13
Revises: 5c1e8f3a9d27
Created: 2026-12-04 15:40:00.000000+00:00

Phase 4 of SITT (ADR 0003): institutional flows per session (FII/DII cash,
FII participant OI), the event calendar (published releases, NSE results,
owner-added India events) and RSS headlines with their scores. Market-wide
facts with no tenant or user column.

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: three new tables. The previous release never reads or writes them.
  - Are new indexes created CONCURRENTLY on large tables?
    Not needed: the tables are created empty in this same migration.
  - Does downgrade() actually reverse upgrade()?
    Yes: it drops the three tables (with their indexes and constraints),
    which is the whole of what upgrade() added. Owner-added events and past
    headlines cannot be re-fetched, so take a backup first if they matter.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9a4f6c2e8b13"
down_revision: str | None = "5c1e8f3a9d27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sitt_flows",
        sa.Column("session", sa.Date(), nullable=False),
        sa.Column("fii_cash", sa.Float(), nullable=True),
        sa.Column("dii_cash", sa.Float(), nullable=True),
        sa.Column("fii_fut_long", sa.BigInteger(), nullable=True),
        sa.Column("fii_fut_short", sa.BigInteger(), nullable=True),
        sa.Column("fii_call_long", sa.BigInteger(), nullable=True),
        sa.Column("fii_call_short", sa.BigInteger(), nullable=True),
        sa.Column("fii_put_long", sa.BigInteger(), nullable=True),
        sa.Column("fii_put_short", sa.BigInteger(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_flows")),
        sa.UniqueConstraint("session", name=op.f("uq_sitt_flows_session")),
    )
    op.create_table(
        "sitt_events",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("country", sa.String(length=8), nullable=False),
        sa.Column("impact", sa.String(length=8), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("symbol", sa.String(length=24), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_events")),
    )
    op.create_index("ix_sitt_events_day", "sitt_events", ["day"], unique=False)
    op.create_index("ix_sitt_events_source", "sitt_events", ["source"], unique=False)
    op.create_table(
        "sitt_headlines",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=400), nullable=False),
        sa.Column("link", sa.String(length=600), nullable=False),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("impact", sa.BigInteger(), nullable=True),
        sa.Column("direction", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("scorer", sa.String(length=12), nullable=True),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_headlines")),
        sa.UniqueConstraint("key", name=op.f("uq_sitt_headlines_key")),
    )
    op.create_index(
        "ix_sitt_headlines_published_at", "sitt_headlines", ["published_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_sitt_headlines_published_at", table_name="sitt_headlines")
    op.drop_table("sitt_headlines")
    op.drop_index("ix_sitt_events_source", table_name="sitt_events")
    op.drop_index("ix_sitt_events_day", table_name="sitt_events")
    op.drop_table("sitt_events")
    op.drop_table("sitt_flows")
