"""The macro/global sweep: fetch every indicator, build readings, store, report health.

Fail soft, never lie. An indicator whose primary source fails tries its
fallback; one that nothing can answer is simply missing from this sweep and
its last stored reading ages into STALE on the page. A provider's health is
recorded from how many of its indicators answered.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from chartnexus.contexts.sitt.application.ports import (
    Clock,
    HealthStore,
    MacroSeriesSource,
    ReadingStore,
)
from chartnexus.contexts.sitt.domain.config import (
    INDICATORS,
    IndicatorSpec,
    SittConfig,
)
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import status_for
from chartnexus.contexts.sitt.domain.readings import MacroReading, build_reading


@dataclass(frozen=True, slots=True)
class SweepResult:
    readings: tuple[MacroReading, ...]
    failed: tuple[str, ...]
    #: Indicator key → why it failed, for the log. Never contains a URL.
    reasons: dict[str, str] = field(default_factory=dict)


class CollectMacro:
    def __init__(
        self,
        *,
        sources: Sequence[MacroSeriesSource],
        store: ReadingStore,
        health: HealthStore,
        clock: Clock,
        config: SittConfig,
        indicators: Sequence[IndicatorSpec] = INDICATORS,
    ) -> None:
        if not sources:
            raise ValueError("CollectMacro needs at least one source.")
        self._sources = tuple(sources)
        self._store = store
        self._health = health
        self._clock = clock
        self._config = config
        self._indicators = tuple(indicators)

    async def __call__(self) -> SweepResult:
        now = self._clock.now()
        limit = asyncio.Semaphore(self._config.sweep.concurrency)
        ok: Counter[str] = Counter()
        failed_by_source: Counter[str] = Counter()

        async def one(spec: IndicatorSpec) -> MacroReading | str:
            """The first fresh reading; else the newest stale one; else why not.

            A source that answers with old data (Yahoo's 2Y future goes quiet
            for days) does not end the search: the fallback may be newer.
            """
            async with limit:
                last_error = "no source supports it"
                best: MacroReading | None = None
                for source in self._sources:
                    if not source.supports(spec):
                        continue
                    try:
                        series = await source.series(spec)
                    except SourceUnavailableError as exc:
                        failed_by_source[source.name] += 1
                        last_error = f"{source.name}: {exc}"
                        continue
                    reading = build_reading(
                        spec,
                        series,
                        now=now,
                        holidays=self._config.holidays,
                        config=self._config.readings,
                    )
                    if reading is None:
                        failed_by_source[source.name] += 1
                        last_error = f"{source.name}: empty series"
                        continue
                    ok[source.name] += 1
                    if not reading.stale:
                        return reading
                    if best is None or reading.data_ts > best.data_ts:
                        best = reading
                return best if best is not None else last_error

        outcomes = await asyncio.gather(*(one(spec) for spec in self._indicators))

        readings: list[MacroReading] = []
        reasons: dict[str, str] = {}
        for spec, outcome in zip(self._indicators, outcomes, strict=True):
            if isinstance(outcome, MacroReading):
                readings.append(outcome)
            else:
                reasons[spec.key] = outcome

        if readings:
            await self._store.save(readings)

        for source in self._sources:
            status = status_for(ok[source.name], failed_by_source[source.name])
            detail = f"{ok[source.name]} ok, {failed_by_source[source.name]} failed"
            await self._health.record(source.name, status, detail)

        return SweepResult(readings=tuple(readings), failed=tuple(sorted(reasons)), reasons=reasons)
