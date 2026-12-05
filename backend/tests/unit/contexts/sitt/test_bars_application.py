"""Phase 5 use cases: the resumable 1-minute backfill and the session-record rebuild."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.application.bars import BackfillBars, RebuildDays
from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG, IST
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import FeedHealth, FeedStatus
from chartnexus.contexts.sitt.domain.intraday import DayRecord, MinuteBar

pytestmark = pytest.mark.unit

#: Saturday 5 Dec 2026, 12:00 IST.
NOW = datetime(2026, 12, 5, 6, 30, tzinfo=UTC)


class Clock:
    def now(self) -> datetime:
        return NOW


class Health:
    def __init__(self) -> None:
        self.records: dict[str, tuple[FeedStatus, str]] = {}

    async def record(self, source: str, status: FeedStatus, detail: str = "") -> None:
        self.records[source] = (status, detail)

    async def all(self) -> list[FeedHealth]:
        return []


def session(day: date, base: float = 100.0, minutes: int = 375) -> list[MinuteBar]:
    start = datetime.combine(day, time(9, 15), IST)
    return [
        MinuteBar(
            ts=start + timedelta(minutes=i),
            open=base,
            high=base + 1 + i * 0.01,
            low=base - 1,
            close=base + i * 0.01,
        )
        for i in range(minutes)
    ]


class Source:
    """Serves one session per calendar day that falls inside the asked span."""

    def __init__(self, *, fail_after: int | None = None, earliest: date | None = None) -> None:
        self.calls: list[tuple[datetime, datetime]] = []
        self._fail_after = fail_after
        self._earliest = earliest

    @property
    def max_span_days(self) -> int:
        return 60

    async def history(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]:
        del underlying
        if self._fail_after is not None and len(self.calls) >= self._fail_after:
            raise SourceUnavailableError("feed is not Kite")
        self.calls.append((start, end))
        out: list[MinuteBar] = []
        day = start.astimezone(IST).date()
        while day <= end.astimezone(IST).date():
            if day.weekday() < 5 and (self._earliest is None or day >= self._earliest):
                out += [b for b in session(day, minutes=3) if start <= b.ts < end]
            day += timedelta(days=1)
        return out


class Bars:
    def __init__(self, held: Sequence[MinuteBar] = ()) -> None:
        self.rows: dict[datetime, MinuteBar] = {b.ts: b for b in held}

    async def save(self, underlying: str, bars: Sequence[MinuteBar], *, source: str) -> int:
        del underlying, source
        new = [b for b in bars if b.ts not in self.rows]
        self.rows.update({b.ts: b for b in new})
        return len(new)

    async def span(self, underlying: str) -> tuple[datetime, datetime] | None:
        del underlying
        return (min(self.rows), max(self.rows)) if self.rows else None

    async def load(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]:
        del underlying
        return sorted((b for b in self.rows.values() if start <= b.ts <= end), key=lambda b: b.ts)

    async def days(self, underlying: str, since: date) -> list[date]:
        del underlying
        held = {b.ts.astimezone(IST).date() for b in self.rows.values()}
        return sorted(d for d in held if d >= since)


class Records:
    def __init__(self) -> None:
        self.rows: dict[date, DayRecord] = {}

    async def save(self, records: Sequence[DayRecord]) -> None:
        self.rows.update({r.day: r for r in records})

    async def load(self, underlying: str, since: date) -> list[DayRecord]:
        del underlying
        return [r for d, r in sorted(self.rows.items()) if d >= since]


class Daily:
    def __init__(self, series: list[DailySeries]) -> None:
        self._series = series

    async def save(self, series: Sequence[DailySeries]) -> None:
        del series

    async def load(self, since: Mapping[str, date]) -> list[DailySeries]:
        return [s for s in self._series if s.key in since]

    async def last_fetched(self) -> datetime | None:
        return None


def backfill(source: Source, bars: Bars, health: Health) -> BackfillBars:
    return BackfillBars(
        source=source, store=bars, health=health, clock=Clock(), config=DEFAULT_CONFIG
    )


async def test_backfill_walks_back_in_spans_and_resumes_from_the_oldest_bar() -> None:
    source, bars, health = Source(), Bars(), Health()
    first = await backfill(source, bars, health)("NIFTY", years=1, pause_seconds=0, max_requests=2)
    assert first.requests == 2
    # Newest span first, ending now; spans are 60 days.
    assert source.calls[0][1] == NOW
    assert source.calls[0][0] == NOW - timedelta(days=60)
    assert source.calls[1][1] == NOW - timedelta(days=60)
    oldest = min(bars.rows)

    newest = max(bars.rows)
    source.calls.clear()
    await backfill(source, bars, health)("NIFTY", years=1, pause_seconds=0, max_requests=2)
    # Forward fill first, from the minute after the newest bar; then back from the oldest.
    assert source.calls[0][0] == newest + timedelta(minutes=1)
    assert source.calls[1][1] == oldest
    assert min(bars.rows) < oldest


async def test_backfill_reaches_the_target_and_stops() -> None:
    source, bars, health = Source(), Bars(), Health()
    result = await backfill(source, bars, health)("NIFTY", years=1, pause_seconds=0)
    # 366 days in 60-day spans: 7 requests.
    assert result.requests == 7
    assert result.span is not None
    assert result.span[0] >= NOW - timedelta(days=366)
    assert health.records["history"][0] is FeedStatus.OK

    source.calls.clear()
    again = await backfill(source, bars, health)("NIFTY", years=1, pause_seconds=0)
    # Already held back to the target: only the forward fill, nothing new.
    assert again.new_bars == 0
    assert all(start > NOW - timedelta(days=61) for start, _ in source.calls)


async def test_backfill_stops_walking_back_where_kite_history_ends() -> None:
    source, bars, health = Source(earliest=date(2026, 8, 3)), Bars(), Health()
    result = await backfill(source, bars, health)("NIFTY", years=5, pause_seconds=0)
    # Spans end 5 Dec, 6 Oct, 7 Aug (holds 3-7 Aug), 8 Jun (empty): stop, not 31 requests.
    assert result.requests == 4
    assert result.span is not None
    assert result.span[0].astimezone(IST).date() == date(2026, 8, 3)


async def test_backfill_stops_on_a_non_kite_feed_and_reports_it() -> None:
    source, bars, health = Source(fail_after=0), Bars(), Health()
    result = await backfill(source, bars, health)("NIFTY", years=1, pause_seconds=0)
    assert result.requests == 0
    assert result.errors == ["feed is not Kite"]
    assert health.records["history"][0] is FeedStatus.DOWN


async def test_forward_only_fill_skips_history() -> None:
    held = session(date(2026, 12, 3), minutes=3)
    source, bars, health = Source(), Bars(held), Health()
    result = await backfill(source, bars, health)("NIFTY", backwards=False, pause_seconds=0)
    assert result.requests == 1
    assert source.calls[0][0] == held[-1].ts + timedelta(minutes=1)
    # Friday 4 Dec's three bars are new.
    assert result.new_bars == 3


async def test_rebuild_chains_records_and_uses_daily_bars_for_the_first() -> None:
    days = [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)]
    bars = Bars([b for i, d in enumerate(days) for b in session(d, base=100.0 + i)])
    records = Records()
    daily = Daily(
        [
            DailySeries(
                key="NIFTY",
                bars=(DailyBar(day=date(2026, 11, 30), open=99, high=100, low=98, close=99.5),),
                source="t",
            ),
            DailySeries(
                key="INDIAVIX",
                bars=(DailyBar(day=date(2026, 11, 30), open=14, high=14, low=14, close=14.0),),
                source="t",
            ),
        ]
    )
    built = await RebuildDays(
        bars=bars, records=records, daily=daily, clock=Clock(), config=DEFAULT_CONFIG
    )(("NIFTY",))
    assert built == {"NIFTY": 4}
    first, second = records.rows[days[0]], records.rows[days[1]]
    assert first.prev_close == 99.5  # from the daily series
    assert first.prev_vix == 14.0
    assert second.prev_close == first.close  # chained from the record before
    assert first.bars == 375
    # Tuesday 1 Dec 2026 is a NIFTY expiry (Tuesday since Sep 2025).
    assert first.expiry is True
