"""sitt foundation: bars, macro readings, module scores, job runs

Revision ID: 0e03cb72b6cd
Revises: d3e8a1f5c9b2
Created: 2026-12-04 19:10:00.000000+00:00

Phase 1 of SITT (ADR 0003). Four market-wide tables with no tenant or user
column: SITT is single-user and a price is the same fact for everyone.

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: new tables only. The previous release never reads or writes them.
  - Are new indexes created CONCURRENTLY on large tables?
    Not needed: every table is created empty in this same migration.
  - Does downgrade() actually reverse upgrade()?
    Yes: it drops the four tables (and their indexes), which is the whole of
    what upgrade() added.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0e03cb72b6cd"
down_revision: str | None = "d3e8a1f5c9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column[object]:
    return sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "sitt_bars_1m",
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Float(), nullable=False),
        sa.Column("high", sa.Float(), nullable=False),
        sa.Column("low", sa.Float(), nullable=False),
        sa.Column("close", sa.Float(), nullable=False),
        sa.Column("volume", sa.BigInteger(), nullable=True),
        sa.Column("oi", sa.BigInteger(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        _id(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_bars_1m")),
        sa.UniqueConstraint("symbol", "ts", name="uq_sitt_bars_1m_symbol_ts"),
    )

    op.create_table(
        "sitt_macro_readings",
        sa.Column("indicator", sa.String(length=16), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("chg_since_close", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=4), nullable=False),
        sa.Column("zscore", sa.Float(), nullable=True),
        sa.Column("base_value", sa.Float(), nullable=True),
        sa.Column("base_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        _id(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_macro_readings")),
        sa.UniqueConstraint("indicator", "ts", "source", name="uq_sitt_macro_readings_point"),
    )
    op.create_index(
        "ix_sitt_macro_readings_indicator_ts",
        "sitt_macro_readings",
        ["indicator", "ts"],
        unique=False,
    )

    op.create_table(
        "sitt_module_scores",
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("run_slot", sa.String(length=32), nullable=False),
        sa.Column("underlying", sa.String(length=16), nullable=False),
        sa.Column("module", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("label", sa.String(length=48), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("data_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _id(),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_module_scores")),
        sa.UniqueConstraint(
            "trade_date", "run_slot", "underlying", "module", name="uq_sitt_module_scores_run"
        ),
    )
    op.create_index(
        "ix_sitt_module_scores_trade_date", "sitt_module_scores", ["trade_date"], unique=False
    )

    op.create_table(
        "sitt_job_runs",
        sa.Column("job", sa.String(length=32), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        _id(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sitt_job_runs")),
    )
    op.create_index(
        "ix_sitt_job_runs_trade_date_job", "sitt_job_runs", ["trade_date", "job"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_sitt_job_runs_trade_date_job", table_name="sitt_job_runs")
    op.drop_table("sitt_job_runs")
    op.drop_index("ix_sitt_module_scores_trade_date", table_name="sitt_module_scores")
    op.drop_table("sitt_module_scores")
    op.drop_index("ix_sitt_macro_readings_indicator_ts", table_name="sitt_macro_readings")
    op.drop_table("sitt_macro_readings")
    op.drop_table("sitt_bars_1m")
