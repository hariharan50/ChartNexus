"""The SITT slot loop, shared by ``chartnexus-sitt`` and the API's local task.

Sleeps until the next enabled slot in ``contexts/sitt/domain/schedule.py`` and
runs it, logging every run in ``sitt_job_runs``. Swallow-and-survive: a slot
that fails is logged and the loop waits for the next one. Phase 3 runs the
global sweep, the 08:45 options engine and the night batch.
"""

from __future__ import annotations

import asyncio
import contextlib

from chartnexus.bootstrap.container import Container
from chartnexus.bootstrap.settings import Settings
from chartnexus.contexts.sitt.application.jobs import run_logged
from chartnexus.contexts.sitt.domain.clock import trade_date_for
from chartnexus.contexts.sitt.domain.schedule import Slot, next_firing
from chartnexus.infrastructure.observability.structured_logging import get_logger
from chartnexus.infrastructure.sitt.build_sitt import SittServices, build_sitt

log = get_logger(__name__)

#: Slots this release can run. Grows phase by phase.
ENABLED_SLOTS: tuple[Slot, ...] = (
    Slot.GLOBAL_SWEEP,
    Slot.OPTIONS_ENGINE,
    Slot.PREOPEN_CAPTURE,
    Slot.NIGHT_BATCH,
)

#: Cap on one sleep, so a laptop that slept through a slot recomputes soon.
_MAX_SLEEP_SECONDS = 300.0


async def run_slot(services: SittServices, slot: Slot) -> str | None:
    """Run one slot with its audit row. Never raises; returns the detail line."""
    job = services.slots.get(slot)
    if job is None:
        log.warning("sitt_slot_not_built", slot=slot.value)
        return None
    trade_date = trade_date_for(services.clock.now(), services.config.holidays)
    try:
        detail = await run_logged(
            slot.value,
            trade_date,
            job,
            log=services.job_log,
            clock=services.clock,
            describe=lambda text: text,
        )
    except Exception as exc:
        log.error("sitt_slot_failed", slot=slot.value, error=repr(exc))
        return None
    log.info("sitt_slot_done", slot=slot.value, detail=detail)
    return detail


async def run_sitt_loop(container: Container, settings: Settings, *, stop: asyncio.Event) -> None:
    if not settings.sitt.enabled:
        log.info("sitt_loop_disabled")
        return
    services = build_sitt(container)
    log.info("sitt_loop_starting", slots=[slot.value for slot in ENABLED_SLOTS])
    try:
        if settings.sitt.sweep_on_start:
            await run_slot(services, Slot.GLOBAL_SWEEP)
        while not stop.is_set():
            now = services.clock.now()
            firing = next_firing(now, ENABLED_SLOTS, services.config.holidays)
            if firing is None:
                log.warning("sitt_no_upcoming_slot")
                delay = _MAX_SLEEP_SECONDS
            else:
                delay = (firing.at - now).total_seconds()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    stop.wait(), timeout=max(1.0, min(delay, _MAX_SLEEP_SECONDS))
                )
            if stop.is_set():
                break
            if firing is not None and services.clock.now() >= firing.at:
                await run_slot(services, firing.slot)
    finally:
        log.info("sitt_loop_stopping")
