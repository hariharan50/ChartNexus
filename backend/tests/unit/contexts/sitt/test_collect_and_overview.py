"""The sweep fails soft, and the overview never shows an old reading as fresh."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.application.collect import CollectMacro
from chartnexus.contexts.sitt.application.overview import GetOverview
from chartnexus.contexts.sitt.domain.clock import Mode
from chartnexus.contexts.sitt.domain.config import (
    DEFAULT_CONFIG,
    INDICATORS_BY_KEY,
    IST,
    IndicatorSpec,
)
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import FeedHealth, FeedStatus
from chartnexus.contexts.sitt.domain.readings import MacroReading, Point, Series

pytestmark = pytest.mark.unit

FRIDAY = date(2026, 12, 4)
NOW = datetime.combine(FRIDAY, time(8, 50), tzinfo=IST)
BRENT = INDICATORS_BY_KEY["BRENT"]
US10Y = INDICATORS_BY_KEY["US10Y"]


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class MemoryStore:
    def __init__(self) -> None:
        self.saved: list[MacroReading] = []

    async def save(self, readings: Sequence[MacroReading]) -> None:
        self.saved.extend(readings)

    async def latest(self) -> list[MacroReading]:
        return list(self.saved)


class MemoryHealth:
    def __init__(self) -> None:
        self.recorded: dict[str, FeedStatus] = {}

    async def record(self, source: str, status: FeedStatus, detail: str = "") -> None:
        self.recorded[source] = status

    async def all(self) -> list[FeedHealth]:
        return [FeedHealth(s, st, NOW) for s, st in self.recorded.items()]


class NoBrokers:
    async def status(self) -> list[FeedHealth]:
        return [FeedHealth("kite", FeedStatus.DOWN, NOW, "not connected")]


class FakeSource:
    def __init__(self, name: str, *, fails: set[str], fred_only: bool = False) -> None:
        self._name = name
        self._fails = fails
        self._fred_only = fred_only

    @property
    def name(self) -> str:
        return self._name

    def supports(self, spec: IndicatorSpec) -> bool:
        return spec.fred is not None if self._fred_only else True

    async def series(self, spec: IndicatorSpec) -> Series:
        if spec.key in self._fails:
            raise SourceUnavailableError(f"{spec.key}: down")
        base = datetime.combine(date(2026, 12, 3), time(15, 30), tzinfo=IST)
        points = (Point(base, 100.0), Point(NOW - timedelta(minutes=5), 101.0))
        return Series(points=points, source=self._name, daily=self._fred_only)


async def test_a_failing_primary_falls_back_and_health_says_degraded() -> None:
    store, health = MemoryStore(), MemoryHealth()
    collect = CollectMacro(
        sources=[
            FakeSource("yahoo", fails={"US10Y"}),
            FakeSource("fred", fails=set(), fred_only=True),
        ],
        store=store,
        health=health,
        clock=FixedClock(NOW),
        config=DEFAULT_CONFIG,
        indicators=[BRENT, US10Y],
    )
    result = await collect()

    by_key = {reading.key: reading for reading in result.readings}
    assert by_key["BRENT"].source == "yahoo"
    assert by_key["US10Y"].source == "fred"
    assert result.failed == ()
    assert health.recorded["yahoo"] is FeedStatus.DEGRADED
    assert health.recorded["fred"] is FeedStatus.OK


class AgedSource(FakeSource):
    """Answers, but with a last print days old."""

    async def series(self, spec: IndicatorSpec) -> Series:
        old = NOW - timedelta(days=4)
        return Series(points=(Point(old, 4.8),), source=self.name)


async def test_a_stale_primary_still_tries_the_fallback_and_keeps_the_newer() -> None:
    store, health = MemoryStore(), MemoryHealth()
    collect = CollectMacro(
        sources=[AgedSource("yahoo", fails=set()), FakeSource("fred", fails=set(), fred_only=True)],
        store=store,
        health=health,
        clock=FixedClock(NOW),
        config=DEFAULT_CONFIG,
        indicators=[US10Y],
    )
    result = await collect()

    (reading,) = result.readings
    assert reading.source == "fred"  # newer than Yahoo's four-day-old print


async def test_an_indicator_nothing_can_answer_is_missing_not_zero() -> None:
    store, health = MemoryStore(), MemoryHealth()
    collect = CollectMacro(
        sources=[FakeSource("yahoo", fails={"BRENT"})],
        store=store,
        health=health,
        clock=FixedClock(NOW),
        config=DEFAULT_CONFIG,
        indicators=[BRENT],
    )
    result = await collect()

    assert result.readings == ()
    assert result.failed == ("BRENT",)
    assert store.saved == []
    assert health.recorded["yahoo"] is FeedStatus.DOWN


async def test_overview_marks_an_aged_reading_stale_and_lists_every_chip() -> None:
    store = MemoryStore()
    store.saved.append(
        MacroReading(
            key="BRENT",
            value=81.3,
            data_ts=NOW - timedelta(hours=18),  # before Thursday's India close
            chg_since_close=2.5,
            unit=BRENT.unit,
            zscore=3.0,
            source="yahoo",
            stale=False,
        )
    )
    overview = await GetOverview(
        readings=store,
        health=MemoryHealth(),
        brokers=NoBrokers(),
        clock=FixedClock(NOW),
        config=DEFAULT_CONFIG,
    )()

    assert overview.mode is Mode.PRE_MARKET
    assert overview.seconds_to_open == 25 * 60
    chips = {chip.key: chip for chip in overview.ticker}
    # Every ticker indicator; ADRs and HK tech feed Global Pulse only.
    assert set(chips) == {key for key, spec in INDICATORS_BY_KEY.items() if spec.ticker}
    assert "ADR_HDB" not in chips
    assert chips["BRENT"].stale is True
    assert chips["BRENT"].flash is False  # never flash a stale number
    assert chips["BRENT"].tone == "bearish"
    assert chips["US10Y"].value is None
    assert chips["US10Y"].stale is True
    assert overview.feeds[0].source == "kite"


async def test_a_fresh_two_sigma_move_flashes() -> None:
    store = MemoryStore()
    store.saved.append(
        MacroReading(
            key="US10Y",
            value=4.3,
            data_ts=NOW - timedelta(minutes=5),
            chg_since_close=9.0,
            unit=US10Y.unit,
            zscore=-2.1,
            source="yahoo",
            stale=False,
        )
    )
    overview = await GetOverview(
        readings=store,
        health=MemoryHealth(),
        brokers=NoBrokers(),
        clock=FixedClock(NOW),
        config=DEFAULT_CONFIG,
    )()
    chip = next(chip for chip in overview.ticker if chip.key == "US10Y")
    assert chip.flash is True
    assert chip.stale is False
