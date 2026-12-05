"""Institutional flows per session: satisfies ``sitt.FlowStore``."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.flows import FlowDay
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import SittFlowRecord
from chartnexus.infrastructure.persistence.postgresql.session import Database

_FIELDS = (
    "fii_cash",
    "dii_cash",
    "fii_fut_long",
    "fii_fut_short",
    "fii_call_long",
    "fii_call_short",
    "fii_put_long",
    "fii_put_short",
)


class SqlAlchemyFlowStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, days: Sequence[FlowDay]) -> None:
        if not days:
            return
        now = datetime.now(UTC)
        async with self._database.session() as session:
            for day in days:
                values = {name: getattr(day, name) for name in _FIELDS}
                insert = pg_insert(SittFlowRecord).values(
                    session=day.session, updated_at=now, **values
                )
                # A field this publication didn't carry keeps the stored value.
                update = {
                    name: func.coalesce(insert.excluded[name], getattr(SittFlowRecord, name))
                    for name in _FIELDS
                }
                await session.execute(
                    insert.on_conflict_do_update(
                        index_elements=["session"], set_={**update, "updated_at": now}
                    )
                )

    async def load(self, since: date) -> list[FlowDay]:
        statement = (
            select(SittFlowRecord)
            .where(SittFlowRecord.session >= since)
            .order_by(SittFlowRecord.session)
        )
        async with self._database.read_session() as session:
            records = (await session.execute(statement)).scalars().all()
            return [
                FlowDay(session=record.session, **{name: getattr(record, name) for name in _FIELDS})
                for record in records
            ]
