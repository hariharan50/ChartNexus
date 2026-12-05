"""Macro readings: satisfies ``sitt.ReadingStore``.

Each repository call opens its own short session from the ``Database``: the
sweep runs in a background loop with no request transaction to share.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.config import Unit
from chartnexus.contexts.sitt.domain.readings import MacroReading
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittMacroReadingRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


class SqlAlchemyMacroReadingStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, readings: Sequence[MacroReading]) -> None:
        if not readings:
            return
        collected_at = datetime.now(UTC)
        rows = [
            {
                "indicator": reading.key,
                "ts": reading.data_ts,
                "value": reading.value,
                "chg_since_close": reading.chg_since_close,
                "unit": reading.unit.value,
                "zscore": reading.zscore,
                "base_value": reading.base_value,
                "base_ts": reading.base_ts,
                "stale": reading.stale,
                "source": reading.source,
                "collected_at": collected_at,
            }
            for reading in readings
        ]
        statement = pg_insert(SittMacroReadingRecord).values(rows)
        # A sweep that finds no new bar re-reads the same point; the change and
        # z-score are recomputed against a moving clock, so refresh them.
        statement = statement.on_conflict_do_update(
            constraint="uq_sitt_macro_readings_point",
            set_={
                "value": statement.excluded.value,
                "chg_since_close": statement.excluded.chg_since_close,
                "zscore": statement.excluded.zscore,
                "base_value": statement.excluded.base_value,
                "base_ts": statement.excluded.base_ts,
                "stale": statement.excluded.stale,
                "collected_at": statement.excluded.collected_at,
            },
        )
        async with self._database.session() as session:
            await session.execute(statement)

    async def latest(self) -> list[MacroReading]:
        statement = (
            select(SittMacroReadingRecord)
            .distinct(SittMacroReadingRecord.indicator)
            .order_by(
                SittMacroReadingRecord.indicator,
                SittMacroReadingRecord.ts.desc(),
                SittMacroReadingRecord.collected_at.desc(),
            )
        )
        # Mapped inside the session: the read session rolls back on exit, which
        # expires every loaded row.
        async with self._database.read_session() as session:
            records = (await session.execute(statement)).scalars().all()
            return [_to_domain(record) for record in records]

    async def history(self, key: str, since: datetime) -> list[MacroReading]:
        statement = (
            select(SittMacroReadingRecord)
            .where(SittMacroReadingRecord.indicator == key, SittMacroReadingRecord.ts >= since)
            .order_by(SittMacroReadingRecord.ts)
        )
        async with self._database.read_session() as session:
            records = (await session.execute(statement)).scalars().all()
            return [_to_domain(record) for record in records]


def _to_domain(record: SittMacroReadingRecord) -> MacroReading:
    return MacroReading(
        key=record.indicator,
        value=record.value,
        data_ts=record.ts,
        chg_since_close=record.chg_since_close,
        unit=Unit(record.unit),
        zscore=record.zscore,
        source=record.source,
        stale=record.stale,
        base_value=record.base_value,
        base_ts=record.base_ts,
    )
