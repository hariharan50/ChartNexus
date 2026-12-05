"""Slot audit rows: satisfies ``sitt.JobRunLog``."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import update

from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import SittJobRunRecord
from chartnexus.infrastructure.persistence.postgresql.session import Database


class SqlAlchemyJobRunLog:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def started(self, job: str, trade_date: date, started_at: datetime) -> UUID:
        record = SittJobRunRecord(
            job=job, trade_date=trade_date, started_at=started_at, status="running", detail=""
        )
        async with self._database.session() as session:
            session.add(record)
            await session.flush()
            return record.id

    async def finished(
        self, run_id: UUID, *, status: str, finished_at: datetime, detail: str = ""
    ) -> None:
        async with self._database.session() as session:
            await session.execute(
                update(SittJobRunRecord)
                .where(SittJobRunRecord.id == run_id)
                .values(status=status, finished_at=finished_at, detail=detail)
            )
