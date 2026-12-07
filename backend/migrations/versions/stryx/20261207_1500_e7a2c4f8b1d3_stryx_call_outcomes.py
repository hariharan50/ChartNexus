"""stryx call outcomes

Adds the parsed levels and the graded outcome to ``stryx_calls``, so STRYX can
measure its own hit rate per entry style and feed it back into the gate.

Revision ID: e7a2c4f8b1d3
Revises: d3e8a1f5c9b2
Created: 2026-12-07 15:00:00.000000+00:00

Checklist before merging:
  - Is this migration safe to run while the previous release is still serving?
    Yes: additive only. Every new column is nullable with no default, so Postgres
    adds them without rewriting the table; the old release never reads them.
  - Are new indexes created CONCURRENTLY on large tables?
    No new index. The grader reads by (tenant_id, created_at), already indexed.
  - Does downgrade() actually reverse upgrade(), or is it deliberately absent?
    It drops the two check constraints and the thirteen columns, in reverse.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a2c4f8b1d3"
down_revision: str | None = "d3e8a1f5c9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEVELS = (
    "entry_low",
    "entry_high",
    "stop_level",
    "target1_level",
    "target2_level",
)
_POINTS = ("outcome_points", "mfe_points", "mae_points")


def upgrade() -> None:
    op.add_column("stryx_calls", sa.Column("symbol", sa.String(length=32), nullable=True))
    op.add_column("stryx_calls", sa.Column("direction", sa.String(length=8), nullable=True))
    for name in _LEVELS:
        op.add_column(
            "stryx_calls", sa.Column(name, sa.Numeric(precision=12, scale=2), nullable=True)
        )
    op.add_column(
        "stryx_calls", sa.Column("score", sa.Numeric(precision=4, scale=1), nullable=True)
    )
    op.add_column("stryx_calls", sa.Column("outcome", sa.String(length=16), nullable=True))
    for name in _POINTS:
        op.add_column(
            "stryx_calls", sa.Column(name, sa.Numeric(precision=12, scale=2), nullable=True)
        )
    op.add_column("stryx_calls", sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_stryx_calls_direction_known"),
        "stryx_calls",
        "direction in ('long', 'short')",
    )
    op.create_check_constraint(
        op.f("ck_stryx_calls_outcome_known"),
        "stryx_calls",
        "outcome in ('target2', 'target1', 'stop', 'not_triggered', 'expired')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_stryx_calls_outcome_known"), "stryx_calls", type_="check")
    op.drop_constraint(op.f("ck_stryx_calls_direction_known"), "stryx_calls", type_="check")
    for name in ("graded_at", *reversed(_POINTS), "outcome", "score", *reversed(_LEVELS)):
        op.drop_column("stryx_calls", name)
    op.drop_column("stryx_calls", "direction")
    op.drop_column("stryx_calls", "symbol")
