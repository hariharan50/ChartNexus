"""Daily bars: satisfies ``sitt.DailyStore``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittDailyBarRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database

#: Rows per INSERT: 8 bound columns each, well under Postgres's parameter cap.
_CHUNK = 2000


class SqlAlchemyDailyBarStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, series: Sequence[DailySeries]) -> None:
        fetched_at = datetime.now(UTC)
        rows = [
            {
                "series": item.key,
                "day": bar.day,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "source": item.source,
                "fetched_at": fetched_at,
            }
            for item in series
            for bar in item.bars
        ]
        if not rows:
            return
        async with self._database.session() as session:
            for start in range(0, len(rows), _CHUNK):
                statement = pg_insert(SittDailyBarRecord).values(rows[start : start + _CHUNK])
                # Yahoo revises the live bar during the day; keep the latest.
                statement = statement.on_conflict_do_update(
                    constraint="uq_sitt_daily_bars_series_day",
                    set_={
                        "open": statement.excluded.open,
                        "high": statement.excluded.high,
                        "low": statement.excluded.low,
                        "close": statement.excluded.close,
                        "source": statement.excluded.source,
                        "fetched_at": statement.excluded.fetched_at,
                    },
                )
                await session.execute(statement)

    async def load(self, since: Mapping[str, date]) -> list[DailySeries]:
        if not since:
            return []
        statement = (
            select(SittDailyBarRecord)
            .where(
                or_(
                    *(
                        (SittDailyBarRecord.series == key) & (SittDailyBarRecord.day >= start)
                        for key, start in since.items()
                    )
                )
            )
            .order_by(SittDailyBarRecord.series, SittDailyBarRecord.day)
        )
        grouped: dict[str, list[DailyBar]] = {}
        sources: dict[str, str] = {}
        async with self._database.read_session() as session:
            for record in (await session.execute(statement)).scalars():
                grouped.setdefault(record.series, []).append(
                    DailyBar(
                        day=record.day,
                        open=record.open,
                        high=record.high,
                        low=record.low,
                        close=record.close,
                    )
                )
                sources[record.series] = record.source
        return [
            DailySeries(key=key, bars=tuple(bars), source=sources[key])
            for key, bars in grouped.items()
        ]

    async def last_fetched(self) -> datetime | None:
        async with self._database.read_session() as session:
            value: datetime | None = (
                await session.execute(select(func.max(SittDailyBarRecord.fetched_at)))
            ).scalar_one_or_none()
            return value
