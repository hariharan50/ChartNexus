"""What each scheduled slot does, shared by the runtime loop and the manual route."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from chartnexus.contexts.sitt.application.adaptive import UpdateAdaptiveWeights
from chartnexus.contexts.sitt.application.bars import BackfillBars, RebuildDays
from chartnexus.contexts.sitt.application.chains import CaptureChains
from chartnexus.contexts.sitt.application.collect import CollectMacro
from chartnexus.contexts.sitt.application.daily import RefreshDaily
from chartnexus.contexts.sitt.application.events import RefreshEvents, RefreshHeadlines
from chartnexus.contexts.sitt.application.flows import RefreshFlows
from chartnexus.contexts.sitt.application.ports import Clock
from chartnexus.contexts.sitt.application.preopen import CapturePreOpen
from chartnexus.contexts.sitt.application.snapshot import RecordSnapshot
from chartnexus.contexts.sitt.domain.clock import Mode, mode_at
from chartnexus.contexts.sitt.domain.config import IST, UNDERLYINGS, SittConfig
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.schedule import Slot


class SlotJobs:
    def __init__(
        self,
        *,
        collect_macro: CollectMacro,
        refresh_daily: RefreshDaily,
        adaptive_weights: UpdateAdaptiveWeights,
        capture_chains: CaptureChains,
        record_snapshot: RecordSnapshot,
        clock: Clock,
        config: SittConfig,
        refresh_flows: RefreshFlows | None = None,
        refresh_events: RefreshEvents | None = None,
        refresh_headlines: RefreshHeadlines | None = None,
        capture_preopen: CapturePreOpen | None = None,
        backfill_bars: BackfillBars | None = None,
        rebuild_days: RebuildDays | None = None,
    ) -> None:
        self._backfill = backfill_bars
        self._rebuild = rebuild_days
        self._flows = refresh_flows
        self._events = refresh_events
        self._headlines = refresh_headlines
        self._preopen = capture_preopen
        self._collect = collect_macro
        self._daily = refresh_daily
        self._weights = adaptive_weights
        self._chains = capture_chains
        self._record = record_snapshot
        self._clock = clock
        self._config = config
        self._jobs: dict[Slot, Callable[[], Awaitable[str]]] = {
            Slot.GLOBAL_SWEEP: self.global_sweep,
            Slot.OPTIONS_ENGINE: self.options_engine,
            Slot.NIGHT_BATCH: self.night_batch,
        }
        if capture_preopen is not None:
            self._jobs[Slot.PREOPEN_CAPTURE] = self.preopen_capture

    @property
    def built(self) -> frozenset[Slot]:
        return frozenset(self._jobs)

    def get(self, slot: Slot) -> Callable[[], Awaitable[str]] | None:
        return self._jobs.get(slot)

    async def global_sweep(self) -> str:
        """Macro readings, daily bars if they are old, the near chains in
        session (so the Gamma Map stays fresh), then every module."""
        sweep = await self._collect()
        daily = await self._daily.ensure_fresh()
        notes = [
            f"{len(sweep.readings)} ok, failed={list(sweep.failed)}",
            "daily fresh" if daily.skipped else f"daily {len(daily.saved)} ok",
        ]
        mode = mode_at(self._clock.now(), self._config.holidays)
        if mode is Mode.LIVE:
            notes.append((await self._chains(monthly=False)).describe())
        notes += await self._context_refresh(flows=mode is not Mode.LIVE)
        notes.append(f"{await self._record(Slot.GLOBAL_SWEEP.value)} modules")
        return "; ".join(notes)

    async def _context_refresh(self, *, flows: bool) -> list[str]:
        """Calendar (every 6 h), headlines, and flows outside the session
        (NSE publishes them in the evening). Each part fails soft."""
        notes: list[str] = []
        if self._events is not None:
            notes.append((await self._events()).describe())
        if self._headlines is not None:
            notes.append((await self._headlines()).describe())
        if flows and self._flows is not None:
            notes.append((await self._flows()).describe())
        return notes

    async def _today_bars(self) -> list[str]:
        """The night batch: the session's 1-minute bars, then recent records."""
        if self._backfill is None or self._rebuild is None:
            return []
        notes = [
            (await self._backfill(underlying, backwards=False)).describe()
            for underlying in UNDERLYINGS
        ]
        since = self._clock.now().astimezone(IST).date() - timedelta(days=10)
        built = await self._rebuild(since=since)
        notes.append(f"day records {built}")
        return notes

    async def preopen_capture(self) -> str:
        """09:00-09:08 every 30 s: equilibrium prices, then every module."""
        if self._preopen is None:
            return "pre-open capture not configured"
        detail = await self._preopen()
        stored = await self._record(Slot.PREOPEN_CAPTURE.value)
        return f"{detail}; {stored} modules"

    async def options_engine(self) -> str:
        """08:45: near and monthly chains for both indices, then every module."""
        chains = await self._chains(monthly=True)
        stored = await self._record(Slot.OPTIONS_ENGINE.value)
        return f"{chains.describe()}; {stored} modules"

    async def night_batch(self) -> str:
        """Daily bars, the closing chains, the adaptive weights, then every module."""
        daily = await self._daily()
        notes = [f"daily {len(daily.saved)} ok, failed={list(daily.failed)}"]
        notes.append((await self._chains(monthly=True)).describe())
        notes += await self._context_refresh(flows=True)
        notes += await self._today_bars()
        try:
            weights = await self._weights()
            notes.append(f"weights as of {weights.as_of}, driver={weights.driver}")
        except SourceUnavailableError as exc:
            notes.append(f"weights skipped: {exc}")
        stored = await self._record(Slot.NIGHT_BATCH.value)
        notes.append(f"{stored} modules")
        return "; ".join(notes)
