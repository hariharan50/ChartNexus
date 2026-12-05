"""1-minute bars and session records: ``sitt.BarStore`` and ``sitt.DayRecordStore``."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.clock import at_ist
from chartnexus.contexts.sitt.domain.intraday import DayLabel, DayRecord, MinuteBar, Shape
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittBarRecord,
    SittDayRecordRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database

#: Rows per INSERT: well under Postgres's 65,535 bind parameters (9 per row).
_BATCH = 2_000


class SqlAlchemyBarStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, underlying: str, bars: Sequence[MinuteBar], *, source: str) -> int:
        new = 0
        async with self._database.session() as session:
            for start in range(0, len(bars), _BATCH):
                rows = [
                    {
                        "symbol": underlying,
                        "ts": bar.ts,
                        "open": bar.open,
                        "high": bar.high,
                        "low": bar.low,
                        "close": bar.close,
                        "volume": None,
                        "oi": None,
                        "source": source,
                    }
                    for bar in bars[start : start + _BATCH]
                ]
                inserted = await session.execute(
                    pg_insert(SittBarRecord)
                    .values(rows)
                    .on_conflict_do_nothing(constraint="uq_sitt_bars_1m_symbol_ts")
                    .returning(SittBarRecord.ts)
                )
                new += len(inserted.scalars().all())
        return new

    async def span(self, underlying: str) -> tuple[datetime, datetime] | None:
        async with self._database.read_session() as session:
            row = (
                await session.execute(
                    select(func.min(SittBarRecord.ts), func.max(SittBarRecord.ts)).where(
                        SittBarRecord.symbol == underlying
                    )
                )
            ).one()
        if row[0] is None or row[1] is None:
            return None
        return row[0], row[1]

    async def load(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]:
        statement = (
            select(
                SittBarRecord.ts,
                SittBarRecord.open,
                SittBarRecord.high,
                SittBarRecord.low,
                SittBarRecord.close,
            )
            .where(
                SittBarRecord.symbol == underlying,
                SittBarRecord.ts >= start,
                SittBarRecord.ts <= end,
            )
            .order_by(SittBarRecord.ts)
        )
        async with self._database.read_session() as session:
            rows = (await session.execute(statement)).all()
        return [MinuteBar(ts=r[0], open=r[1], high=r[2], low=r[3], close=r[4]) for r in rows]

    async def days(self, underlying: str, since: date) -> list[date]:
        local_day = func.date(func.timezone("Asia/Kolkata", SittBarRecord.ts))
        statement = (
            select(local_day)
            .where(
                SittBarRecord.symbol == underlying, SittBarRecord.ts >= at_ist(since, time(0, 0))
            )
            .group_by(local_day)
            .order_by(local_day)
        )
        async with self._database.read_session() as session:
            return list((await session.execute(statement)).scalars().all())


class SqlAlchemyDayRecordStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, records: Sequence[DayRecord]) -> None:
        if not records:
            return
        now = datetime.now(UTC)
        async with self._database.session() as session:
            for start in range(0, len(records), 500):
                rows = []
                for record in records[start : start + 500]:
                    values = asdict(record)
                    values["shape"] = record.shape.value
                    values["label"] = record.label.value
                    values["computed_at"] = now
                    rows.append(values)
                insert = pg_insert(SittDayRecordRecord).values(rows)
                update = {
                    name: insert.excluded[name]
                    for name in rows[0]
                    if name not in ("underlying", "day")
                }
                await session.execute(
                    insert.on_conflict_do_update(
                        constraint="uq_sitt_day_records_underlying_day", set_=update
                    )
                )

    async def load(self, underlying: str, since: date) -> list[DayRecord]:
        statement = (
            select(SittDayRecordRecord)
            .where(SittDayRecordRecord.underlying == underlying, SittDayRecordRecord.day >= since)
            .order_by(SittDayRecordRecord.day)
        )
        async with self._database.read_session() as session:
            records = (await session.execute(statement)).scalars().all()
            return [
                DayRecord(
                    underlying=r.underlying,
                    day=r.day,
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    prev_close=r.prev_close,
                    ib_high=r.ib_high,
                    ib_low=r.ib_low,
                    poc=r.poc,
                    vah=r.vah,
                    val=r.val,
                    shape=Shape(r.shape),
                    label=DayLabel(r.label),
                    prev_vix=r.prev_vix,
                    cpr_width_pct=r.cpr_width_pct,
                    expiry=r.expiry,
                    filled_1030=r.filled_1030,
                    filled_close=r.filled_close,
                    bars=r.bars,
                )
                for r in records
            ]
