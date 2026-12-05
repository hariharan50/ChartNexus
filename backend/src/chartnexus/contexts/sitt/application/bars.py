"""1-minute history: the resumable Kite backfill and the per-session records.

The backfill walks **backwards** from the oldest stored bar (or now) to the
target start, one span at a time, then forwards from the newest stored bar
to now. Stopping and re-running continues where it left off without any
progress table: the stored bars are the progress. Walking back stops at the
first span with no bars at all (60 days without a session means Kite holds
nothing older) and history starting within a week of the target counts as
complete.

Records are rebuilt from the stored bars, oldest first, because each one
needs the session before it (previous close, CPR width, shape).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from chartnexus.contexts.sitt.application.ports import (
    BarStore,
    Clock,
    DailyStore,
    DayRecordStore,
    HealthStore,
    MinuteBarSource,
)
from chartnexus.contexts.sitt.domain.clock import at_ist
from chartnexus.contexts.sitt.domain.config import IST, UNDERLYINGS, SittConfig
from chartnexus.contexts.sitt.domain.daily import DailySeries, by_key
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import FeedStatus
from chartnexus.contexts.sitt.domain.intraday import DayRecord, build_record, session_days

HEALTH_SOURCE = "history"
#: How far back the records reach for matching (and how far they are reloaded).
_RECORD_YEARS = 6
_DONE_WITHIN = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class BackfillResult:
    underlying: str
    requests: int
    new_bars: int
    span: tuple[datetime, datetime] | None
    errors: list[str] = field(default_factory=list)

    def describe(self) -> str:
        if self.span is None:
            held = "nothing held"
        else:
            held = f"held {self.span[0].astimezone(IST).date()} .. {self.span[1].astimezone(IST).date()}"
        error = f", error: {self.errors[0]}" if self.errors else ""
        return (
            f"{self.underlying}: {self.requests} requests, {self.new_bars} new bars, {held}{error}"
        )


class BackfillBars:
    def __init__(
        self,
        *,
        source: MinuteBarSource,
        store: BarStore,
        health: HealthStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._source = source
        self._store = store
        self._health = health
        self._clock = clock
        self._config = config

    async def __call__(
        self,
        underlying: str,
        *,
        years: int | None = None,
        backwards: bool = True,
        pause_seconds: float = 0.4,
        max_requests: int | None = None,
    ) -> BackfillResult:
        now = self._clock.now()
        target = now - timedelta(days=366 * (years or self._config.daytype.history_years))
        step = timedelta(days=self._source.max_span_days)
        requests = new = 0
        errors: list[str] = []
        span = await self._store.span(underlying)

        windows: list[tuple[datetime, datetime, bool]] = []
        if span is not None:
            # Forwards first: today's missing bars matter most.
            cursor = span[1] + timedelta(minutes=1)
            while cursor < now:
                windows.append((cursor, min(cursor + step, now), False))
                cursor += step
        # History that starts within a week of the target is complete: the gap
        # is a weekend or holidays, and asking again would return nothing.
        if backwards and (span is None or span[0] - target > _DONE_WITHIN):
            end = span[0] if span is not None else now
            while end > target:
                windows.append((max(end - step, target), end, True))
                end -= step

        for start, end, backward in windows:
            if max_requests is not None and requests >= max_requests:
                break
            try:
                bars = await self._source.history(underlying, start, end)
            except SourceUnavailableError as exc:
                errors.append(str(exc))
                break
            requests += 1
            if bars:
                new += await self._store.save(underlying, bars, source="kite")
            elif backward:
                # No session in a whole span: Kite holds nothing older.
                break
            await asyncio.sleep(pause_seconds)

        result = BackfillResult(
            underlying=underlying,
            requests=requests,
            new_bars=new,
            span=await self._store.span(underlying),
            errors=errors,
        )
        await self._health.record(
            HEALTH_SOURCE,
            FeedStatus.DOWN
            if errors and not requests
            else FeedStatus.OK
            if not errors
            else FeedStatus.DEGRADED,
            result.describe(),
        )
        return result


class RebuildDays:
    def __init__(
        self,
        *,
        bars: BarStore,
        records: DayRecordStore,
        daily: DailyStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._bars = bars
        self._records = records
        self._daily = daily
        self._clock = clock
        self._config = config

    async def __call__(
        self, underlyings: Sequence[str] = UNDERLYINGS, *, since: date | None = None
    ) -> dict[str, int]:
        """Rebuild records for every session with bars from ``since`` (default: all)."""
        today = self._clock.now().astimezone(IST).date()
        start = since or today - timedelta(days=366 * _RECORD_YEARS)
        lookback = start - timedelta(days=10)
        daily = by_key(await self._daily.load(dict.fromkeys((*underlyings, "INDIAVIX"), lookback)))
        out: dict[str, int] = {}
        for underlying in underlyings:
            out[underlying] = await self._one(underlying, start, today, daily)
        return out

    async def _one(
        self, underlying: str, start: date, today: date, daily: dict[str, DailySeries]
    ) -> int:
        days = [day for day in await self._bars.days(underlying, start) if day <= today]
        if not days:
            return 0
        previous = [
            r
            for r in await self._records.load(underlying, start - timedelta(days=10))
            if r.day < days[0]
        ]
        prev: DayRecord | None = previous[-1] if previous else None
        index = daily.get(underlying)
        vix = daily.get("INDIAVIX")
        built: list[DayRecord] = []
        # A month of bars per read keeps memory flat over five years.
        for chunk_start in range(0, len(days), 22):
            chunk = days[chunk_start : chunk_start + 22]
            bars = await self._bars.load(
                underlying, at_ist(chunk[0], time(0, 0)), at_ist(chunk[-1], time(23, 59))
            )
            grouped = session_days(bars)
            for day in chunk:
                prev_daily = _prev_hlc(index, day)
                record = build_record(
                    underlying=underlying,
                    day=day,
                    bars=grouped.get(day, []),
                    prev=prev
                    if prev is not None and (prev_daily is None or prev.day >= prev_daily[3])
                    else None,
                    prev_daily=prev_daily[:3] if prev_daily else None,
                    prev_vix=_prev_close(vix, day),
                    profile_config=self._config.profile,
                    daytype_config=self._config.daytype,
                )
                if record is not None:
                    built.append(record)
                    prev = record
        await self._records.save(built)
        return len(built)


def _prev_hlc(series: DailySeries | None, day: date) -> tuple[float, float, float, date] | None:
    if series is None:
        return None
    before = series.before(day)
    if not before:
        return None
    bar = before[-1]
    return bar.high, bar.low, bar.close, bar.day


def _prev_close(series: DailySeries | None, day: date) -> float | None:
    if series is None:
        return None
    before = series.before(day)
    return before[-1].close if before else None
