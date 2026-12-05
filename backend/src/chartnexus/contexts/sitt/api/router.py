"""SITT routes (ADR 0003).

* ``GET  /sitt/overview``  - mode, countdown, feed dots and the macro ticker.
* ``GET  /sitt/snapshot?underlying=NIFTY`` - every module and the Level Ladder.
  Both are for any signed-in user: SITT is one shared terminal.
  SITT keeps no per-user data and has no AI features and no alerts (owner
  decision 2026-12-05).
* ``POST /sitt/jobs/{job}/run`` - run a slot now. A developer tool: local
  environment only, and admin only, because it spends outbound requests on
  demand. The role is re-read from Postgres on every request.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter

from chartnexus.contexts.sitt.api.dependencies import Services
from chartnexus.contexts.sitt.api.schemas import (
    JobRunResponse,
    OverviewResponse,
    SnapshotResponse,
)
from chartnexus.contexts.sitt.application.jobs import run_logged
from chartnexus.contexts.sitt.domain.clock import trade_date_for
from chartnexus.contexts.sitt.domain.schedule import Slot
from chartnexus.infrastructure.observability.structured_logging import get_logger
from chartnexus.infrastructure.transport.http.dependencies import CurrentPrincipal, Principal
from chartnexus.shared_kernel.domain.errors import AuthorizationError, NotFoundError

log = get_logger(__name__)

router = APIRouter(prefix="/sitt", tags=["sitt"])


async def _require_admin(principal: Principal, services: Services) -> None:
    if not await services.gate.is_admin(principal.user_id):
        log.warning("sitt_access_denied", user_id=str(principal.user_id))
        raise AuthorizationError("You do not have permission to view this page.")


@router.get(
    "/overview",
    response_model=OverviewResponse,
    summary="SITT header and macro ticker",
)
async def overview(_: CurrentPrincipal, services: Services) -> OverviewResponse:
    return OverviewResponse.of(await services.overview())


@router.get(
    "/snapshot",
    response_model=SnapshotResponse,
    summary="Every SITT module and the Level Ladder for one index",
)
async def snapshot(
    _: CurrentPrincipal,
    services: Services,
    underlying: Literal["NIFTY", "SENSEX"] = "NIFTY",
) -> SnapshotResponse:
    return SnapshotResponse.of(await services.snapshot(underlying))


Underlying = Literal["NIFTY", "SENSEX"]


@router.post(
    "/jobs/{job}/run",
    response_model=JobRunResponse,
    summary="Run a SITT slot now (admin only, local environment only)",
)
async def run_job(job: str, principal: CurrentPrincipal, services: Services) -> JobRunResponse:
    await _require_admin(principal, services)
    if not services.manual_jobs:
        raise NotFoundError("Job", job)
    try:
        slot = Slot(job)
    except ValueError:
        raise NotFoundError("Job", job) from None
    work = services.slots.get(slot)
    if work is None:
        raise NotFoundError("Job", job)

    trade_date = trade_date_for(services.clock.now(), services.config.holidays)
    detail = await run_logged(
        slot.value,
        trade_date,
        work,
        log=services.job_log,
        clock=services.clock,
        describe=lambda text: text,
    )
    services.snapshot.forget()
    log.info("sitt_job_run_manual", job=slot.value, detail=detail)
    return JobRunResponse(job=slot.value, detail=detail)
