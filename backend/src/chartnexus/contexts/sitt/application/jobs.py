"""Run a slot's job with an audit row in ``sitt_job_runs``.

The job's own failure is recorded and re-raised for the caller's log. A failure
to *write the audit row* is never allowed to stop the job: the job runs with
or without its paper trail.
"""

from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from datetime import date
from uuid import UUID

from chartnexus.contexts.sitt.application.ports import Clock, JobRunLog

_MAX_DETAIL = 500


async def run_logged[T](
    job: str,
    trade_date: date,
    work: Callable[[], Awaitable[T]],
    *,
    log: JobRunLog,
    clock: Clock,
    describe: Callable[[T], str] = lambda _: "",
) -> T:
    run_id: UUID | None = None
    with contextlib.suppress(Exception):
        run_id = await log.started(job, trade_date, clock.now())

    async def finish(status: str, detail: str) -> None:
        if run_id is None:
            return
        with contextlib.suppress(Exception):
            await log.finished(
                run_id, status=status, finished_at=clock.now(), detail=detail[:_MAX_DETAIL]
            )

    try:
        result = await work()
    except Exception as exc:
        await finish("failed", repr(exc))
        raise
    await finish("ok", describe(result))
    return result
