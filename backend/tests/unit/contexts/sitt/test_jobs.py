"""A slot runs with its audit row, and runs even when the audit write fails."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest

from chartnexus.contexts.sitt.application.jobs import run_logged

pytestmark = pytest.mark.unit

DAY = date(2026, 12, 4)


class Clock:
    def now(self) -> datetime:
        return datetime(2026, 12, 4, 3, 0, tzinfo=UTC)


class Log:
    def __init__(self, *, broken: bool = False) -> None:
        self.broken = broken
        self.rows: dict[UUID, str] = {}

    async def started(self, job: str, trade_date: date, started_at: datetime) -> UUID:
        if self.broken:
            raise RuntimeError("database down")
        run_id = uuid4()
        self.rows[run_id] = "running"
        return run_id

    async def finished(
        self, run_id: UUID, *, status: str, finished_at: datetime, detail: str = ""
    ) -> None:
        self.rows[run_id] = status


async def test_success_is_recorded() -> None:
    log = Log()

    async def work() -> int:
        return 7

    assert await run_logged("global_sweep", DAY, work, log=log, clock=Clock()) == 7
    assert list(log.rows.values()) == ["ok"]


async def test_failure_is_recorded_and_re_raised() -> None:
    log = Log()

    async def work() -> int:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await run_logged("global_sweep", DAY, work, log=log, clock=Clock())
    assert list(log.rows.values()) == ["failed"]


async def test_a_broken_audit_log_does_not_stop_the_job() -> None:
    ran: list[bool] = []

    async def work() -> int:
        ran.append(True)
        return 1

    assert await run_logged("global_sweep", DAY, work, log=Log(broken=True), clock=Clock()) == 1
    assert ran == [True]
