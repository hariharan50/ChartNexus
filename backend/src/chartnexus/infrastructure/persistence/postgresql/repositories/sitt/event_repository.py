"""Calendar events and headlines: ``sitt.EventStore`` and ``sitt.HeadlineStore``."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.events import CalendarEvent, EventKind, Headline, Impact
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittEventRecord,
    SittHeadlineRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


class SqlAlchemyEventStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def replace(self, source: str, events: Sequence[CalendarEvent], *, since: date) -> None:
        now = datetime.now(UTC)
        async with self._database.session() as session:
            await session.execute(
                delete(SittEventRecord).where(
                    SittEventRecord.source == source, SittEventRecord.day >= since
                )
            )
            for event in events:
                if event.day < since:
                    continue
                session.add(_record(event, now))

    async def add(self, event: CalendarEvent) -> None:
        async with self._database.session() as session:
            session.add(_record(event, datetime.now(UTC)))

    async def remove(self, source: str, day: date, title: str) -> int:
        async with self._database.session() as session:
            result = await session.execute(
                delete(SittEventRecord).where(
                    SittEventRecord.source == source,
                    SittEventRecord.day == day,
                    SittEventRecord.title == title,
                )
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def between(self, start: date, end: date) -> list[CalendarEvent]:
        statement = (
            select(SittEventRecord)
            .where(SittEventRecord.day >= start, SittEventRecord.day <= end)
            .order_by(SittEventRecord.day, SittEventRecord.at)
        )
        async with self._database.read_session() as session:
            records = (await session.execute(statement)).scalars().all()
            return [_event(record) for record in records]

    async def last_refreshed(self, source: str) -> datetime | None:
        async with self._database.read_session() as session:
            latest: datetime | None = await session.scalar(
                select(func.max(SittEventRecord.fetched_at)).where(SittEventRecord.source == source)
            )
            return latest


def _record(event: CalendarEvent, now: datetime) -> SittEventRecord:
    return SittEventRecord(
        day=event.day,
        at=event.at,
        title=event.title[:200],
        country=event.country[:8],
        impact=event.impact.value,
        kind=event.kind.value,
        source=event.source[:16],
        symbol=event.symbol,
        fetched_at=now,
    )


def _event(record: SittEventRecord) -> CalendarEvent:
    return CalendarEvent(
        day=record.day,
        title=record.title,
        country=record.country,
        impact=Impact(record.impact),
        kind=EventKind(record.kind),
        source=record.source,
        at=record.at,
        symbol=record.symbol,
    )


class SqlAlchemyHeadlineStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def add(self, headlines: Sequence[Headline]) -> int:
        if not headlines:
            return 0
        statement = (
            pg_insert(SittHeadlineRecord)
            .values(
                [
                    {
                        "key": h.key,
                        "title": h.title[:400],
                        "link": h.link[:600],
                        "source": h.source[:24],
                        "published_at": h.published_at,
                        "reason": "",
                    }
                    for h in headlines
                ]
            )
            .on_conflict_do_nothing(index_elements=["key"])
            .returning(SittHeadlineRecord.key)
        )
        async with self._database.session() as session:
            inserted = (await session.execute(statement)).scalars().all()
            return len(inserted)

    async def unscored(self, limit: int) -> list[Headline]:
        statement = (
            select(SittHeadlineRecord)
            .where(SittHeadlineRecord.scorer.is_(None))
            .order_by(SittHeadlineRecord.published_at.desc())
            .limit(limit)
        )
        async with self._database.read_session() as session:
            return [_headline(r) for r in (await session.execute(statement)).scalars().all()]

    async def save_scores(self, headlines: Sequence[Headline]) -> None:
        now = datetime.now(UTC)
        async with self._database.session() as session:
            for h in headlines:
                await session.execute(
                    update(SittHeadlineRecord)
                    .where(SittHeadlineRecord.key == h.key)
                    .values(
                        impact=h.impact,
                        direction=h.direction,
                        reason=h.reason[:200],
                        scorer=h.scorer,
                        scored_at=now,
                    )
                )

    async def since(self, moment: datetime) -> list[Headline]:
        statement = (
            select(SittHeadlineRecord)
            .where(SittHeadlineRecord.published_at >= moment)
            .order_by(SittHeadlineRecord.published_at.desc())
        )
        async with self._database.read_session() as session:
            return [_headline(r) for r in (await session.execute(statement)).scalars().all()]


def _headline(record: SittHeadlineRecord) -> Headline:
    return Headline(
        key=record.key,
        title=record.title,
        link=record.link,
        source=record.source,
        published_at=record.published_at,
        impact=record.impact,
        direction=record.direction,
        reason=record.reason,
        scorer=record.scorer,
    )
