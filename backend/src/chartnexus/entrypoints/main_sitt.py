"""SITT worker process: ``uv run chartnexus-sitt``.

Runs the SITT slot loop in its own process for deployed environments. Locally
the API runs the same loop in-process (``CN_SITT_IN_PROCESS``). The loop lives
in :mod:`entrypoints.sitt_runtime` so the two cannot drift.

``chartnexus-sitt run-slot <slot>`` runs one slot once and exits.
``chartnexus-sitt events add|list|remove`` manages the India events there is
no free feed for (RBI policy, CPI, GDP). ``chartnexus-sitt backfill-flows``
reads past FII participant-OI files so the percentiles have a year of history.
``chartnexus-sitt backfill-bars`` pulls 1-minute index history from Kite (resumable),
then ``rebuild-days`` turns it into one record per session (profile, day type).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
from datetime import date, datetime, time, timedelta

from chartnexus.bootstrap.container import Container
from chartnexus.bootstrap.logging import configure_logging
from chartnexus.bootstrap.settings import Settings, get_settings
from chartnexus.contexts.sitt.domain.config import IST, UNDERLYINGS
from chartnexus.contexts.sitt.domain.events import Impact
from chartnexus.contexts.sitt.domain.schedule import Slot
from chartnexus.entrypoints.catalog_runtime import load_registry, registry_kept_current
from chartnexus.entrypoints.sitt_runtime import run_sitt_loop, run_slot
from chartnexus.infrastructure.observability.structured_logging import get_logger
from chartnexus.infrastructure.sitt.build_sitt import build_sitt
from chartnexus.infrastructure.sitt.events.calendar_sources import owner_event

log = get_logger(__name__)


async def _run(settings: Settings) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    await load_registry(container)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    try:
        async with registry_kept_current(container, settings, stop=stop):
            await run_sitt_loop(container, settings, stop=stop)
    finally:
        log.info("sitt_stopping")
        await container.aclose()


async def _run_once(settings: Settings, slot: Slot) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    try:
        await load_registry(container)
        await run_slot(build_sitt(container), slot)
    finally:
        await container.aclose()


async def _events(settings: Settings, args: argparse.Namespace) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    try:
        store = build_sitt(container).event_store
        if args.action == "add":
            at = None
            if args.time:
                at = datetime.combine(args.day, time.fromisoformat(args.time), IST)
            await store.add(owner_event(args.day, args.title, Impact(args.impact), at=at))
            print(f"added: {args.day} {args.title} ({args.impact})")
        elif args.action == "remove":
            removed = await store.remove("owner", args.day, args.title)
            print(f"removed {removed}")
        else:
            today = datetime.now(IST).date()
            for event in await store.between(
                today - timedelta(days=1), today + timedelta(days=args.days)
            ):
                clock = event.at.astimezone(IST).strftime("%H:%M") if event.at else "--:--"
                print(
                    f"{event.day} {clock} {event.country:4} {event.impact.value:6} {event.source:12} {event.title}"
                )
    finally:
        await container.aclose()


async def _backfill_flows(settings: Settings, sessions: int) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    try:
        result = await build_sitt(container).refresh_flows.backfill(sessions)
        print(result.describe())
    finally:
        await container.aclose()


async def _backfill_bars(settings: Settings, args: argparse.Namespace) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    try:
        await load_registry(container)
        services = build_sitt(container)
        for underlying in args.underlying:
            result = await services.backfill_bars(
                underlying, years=args.years, max_requests=args.max_requests
            )
            print(result.describe())
        if not args.no_rebuild:
            print(f"day records: {await services.rebuild_days(tuple(args.underlying))}")
    finally:
        await container.aclose()


async def _rebuild_days(settings: Settings, underlyings: list[str]) -> None:
    configure_logging(settings)
    container = Container.create(settings, use_db_pool=False)
    try:
        print(f"day records: {await build_sitt(container).rebuild_days(tuple(underlyings))}")
    finally:
        await container.aclose()


def run() -> None:
    """Console-script entrypoint."""
    parser = argparse.ArgumentParser(prog="chartnexus-sitt")
    commands = parser.add_subparsers(dest="command")
    once = commands.add_parser("run-slot", help="Run one SITT slot now and exit.")
    once.add_argument("slot", choices=[slot.value for slot in Slot])

    events = commands.add_parser("events", help="India events added by hand (RBI, CPI, GDP).")
    actions = events.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add")
    add.add_argument("day", type=date.fromisoformat, help="YYYY-MM-DD")
    add.add_argument("title")
    add.add_argument("--impact", choices=[i.value for i in Impact], default=Impact.HIGH.value)
    add.add_argument("--time", help="HH:MM IST")
    remove = actions.add_parser("remove")
    remove.add_argument("day", type=date.fromisoformat)
    remove.add_argument("title")
    listing = actions.add_parser("list")
    listing.add_argument("--days", type=int, default=14)

    backfill = commands.add_parser(
        "backfill-flows", help="Read past FII participant-OI files (about 1 s apart)."
    )
    backfill.add_argument("--sessions", type=int, default=250)

    bars = commands.add_parser(
        "backfill-bars", help="Pull 1-minute index history from Kite (resumable), then rebuild."
    )
    bars.add_argument("--underlying", nargs="+", default=list(UNDERLYINGS), choices=UNDERLYINGS)
    bars.add_argument("--years", type=int, default=None, help="Default: 5")
    bars.add_argument("--max-requests", type=int, default=None, help="Stop after N Kite calls")
    bars.add_argument("--no-rebuild", action="store_true")
    rebuild = commands.add_parser(
        "rebuild-days", help="Recompute session records from stored bars."
    )
    rebuild.add_argument("--underlying", nargs="+", default=list(UNDERLYINGS), choices=UNDERLYINGS)
    args = parser.parse_args()

    settings = get_settings()
    if args.command == "run-slot":
        asyncio.run(_run_once(settings, Slot(args.slot)))
    elif args.command == "events":
        asyncio.run(_events(settings, args))
    elif args.command == "backfill-flows":
        asyncio.run(_backfill_flows(settings, args.sessions))
    elif args.command == "backfill-bars":
        asyncio.run(_backfill_bars(settings, args))
    elif args.command == "rebuild-days":
        asyncio.run(_rebuild_days(settings, args.underlying))
    else:
        asyncio.run(_run(settings))


if __name__ == "__main__":
    run()
