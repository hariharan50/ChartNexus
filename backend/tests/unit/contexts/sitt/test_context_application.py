"""Phase 4 use cases: ADR netting, calendar/headline/flow refreshes, pre-open capture."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import pytest

from chartnexus.contexts.sitt.application.context import ContextModules
from chartnexus.contexts.sitt.application.events import RefreshEvents, RefreshHeadlines
from chartnexus.contexts.sitt.application.flows import RefreshFlows
from chartnexus.contexts.sitt.application.preopen import CapturePreOpen
from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG, Unit
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.events import CalendarEvent, EventKind, Headline, Impact
from chartnexus.contexts.sitt.domain.flows import FlowDay
from chartnexus.contexts.sitt.domain.health import FeedHealth, FeedStatus
from chartnexus.contexts.sitt.domain.readings import MacroReading

pytestmark = pytest.mark.unit

FRIDAY = date(2026, 12, 4)
#: Friday 21:00 IST.
EVENING = datetime(2026, 12, 4, 15, 30, tzinfo=UTC)
#: Monday 09:05 IST, inside the pre-open.
PREOPEN = datetime(2026, 12, 7, 3, 35, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class Health:
    def __init__(self) -> None:
        self.records: dict[str, tuple[FeedStatus, str]] = {}

    async def record(self, source: str, status: FeedStatus, detail: str = "") -> None:
        self.records[source] = (status, detail)

    async def all(self) -> list[FeedHealth]:
        return []


class Weights:
    def weights(self, underlying: str) -> dict[str, float]:
        del underlying
        return {"HDFCBANK": 13.2, "ICICIBANK": 9.0, "RELIANCE": 8.5, "INFY": 5.0, "WIPRO": 0.7}


class Readings:
    def __init__(self) -> None:
        self.saved: list[MacroReading] = []

    async def save(self, readings: Sequence[MacroReading]) -> None:
        self.saved += readings

    async def latest(self) -> list[MacroReading]:
        return []

    async def history(self, key: str, since: datetime) -> list[MacroReading]:
        del key, since
        return []


def reading(key: str, change: float) -> MacroReading:
    return MacroReading(
        key=key,
        value=40.0,
        data_ts=EVENING,
        chg_since_close=change,
        unit=Unit.PERCENT,
        zscore=None,
        source="test",
        stale=False,
    )


def stock(symbol: str, before: float, close: float) -> DailySeries:
    return DailySeries(
        key=symbol,
        bars=(
            DailyBar(day=date(2026, 12, 3), open=before, high=before, low=before, close=before),
            DailyBar(day=FRIDAY, open=close, high=close, low=close, close=close),
        ),
        source="test",
    )


def modules() -> ContextModules:
    return ContextModules(
        readings=Readings(),
        chains=None,  # type: ignore[arg-type]
        flows=None,  # type: ignore[arg-type]
        buildups=None,  # type: ignore[arg-type]
        events=None,  # type: ignore[arg-type]
        headlines=None,  # type: ignore[arg-type]
        weights=Weights(),
        config=DEFAULT_CONFIG,
    )


def test_adrs_are_netted_of_their_home_stocks_india_day() -> None:
    readings = {"ADR_HDB": reading("ADR_HDB", 2.5), "ADR_IBN": reading("ADR_IBN", 1.0)}
    daily = {"HDFCBANK": stock("HDFCBANK", 1_000.0, 1_015.0)}  # +1.5% in India
    adjusted = modules().adr_adjusted(readings, daily, EVENING)
    hdb = adjusted["ADR_HDB"].chg_since_close
    assert hdb == pytest.approx(1.0)
    # No ICICIBANK bar for Friday: dropped, never double counted.
    assert "ADR_IBN" not in adjusted
    # The input is left alone.
    assert readings["ADR_HDB"].chg_since_close == 2.5


def test_adr_with_a_stale_home_bar_is_dropped() -> None:
    old = DailySeries(
        key="INFY",
        bars=(
            DailyBar(day=date(2026, 12, 2), open=1, high=1, low=1, close=1),
            DailyBar(day=date(2026, 12, 3), open=1, high=1, low=1, close=1),
        ),
        source="test",
    )
    adjusted = modules().adr_adjusted(
        {"ADR_INFY": reading("ADR_INFY", 0.5)}, {"INFY": old}, EVENING
    )
    assert "ADR_INFY" not in adjusted


class Calendar:
    def __init__(self, name: str, events: list[CalendarEvent] | Exception) -> None:
        self._name = name
        self._events = events
        self.calls = 0

    @property
    def name(self) -> str:
        return self._name

    async def fetch(self) -> list[CalendarEvent]:
        self.calls += 1
        if isinstance(self._events, Exception):
            raise self._events
        return self._events


class EventStore:
    def __init__(self, refreshed: dict[str, datetime] | None = None) -> None:
        self.replaced: dict[str, list[CalendarEvent]] = {}
        self._refreshed = refreshed or {}

    async def replace(self, source: str, events: Sequence[CalendarEvent], *, since: date) -> None:
        del since
        self.replaced[source] = list(events)

    async def between(self, start: date, end: date) -> list[CalendarEvent]:
        del start, end
        return []

    async def last_refreshed(self, source: str) -> datetime | None:
        return self._refreshed.get(source)


NFP = CalendarEvent(
    day=FRIDAY,
    title="NFP",
    country="USD",
    impact=Impact.HIGH,
    kind=EventKind.MACRO,
    source="forexfactory",
)


async def test_calendar_refresh_skips_fresh_sources_and_fails_soft() -> None:
    fresh = Calendar("forexfactory", [NFP])
    broken = Calendar("nse", SourceUnavailableError("blocked"))
    store = EventStore({"forexfactory": EVENING - timedelta(hours=1)})
    health = Health()
    result = await RefreshEvents(
        sources=(fresh, broken), store=store, health=health, clock=Clock(EVENING)
    )()
    assert fresh.calls == 0
    assert result.skipped == ("forexfactory",)
    assert result.failed == {"nse": "blocked"}
    assert health.records["calendar"][0] is FeedStatus.DOWN

    forced = await RefreshEvents(
        sources=(fresh,), store=store, health=health, clock=Clock(EVENING)
    )(force=True)
    assert forced.refreshed == ("forexfactory",)
    assert store.replaced["forexfactory"] == [NFP]
    assert health.records["calendar"][0] is FeedStatus.OK


class Feed:
    def __init__(self, name: str, headlines: list[Headline] | Exception) -> None:
        self._name = name
        self._headlines = headlines

    @property
    def name(self) -> str:
        return self._name

    async def fetch(self) -> list[Headline]:
        if isinstance(self._headlines, Exception):
            raise self._headlines
        return self._headlines


class HeadlineStore:
    def __init__(self) -> None:
        self.rows: dict[str, Headline] = {}

    async def add(self, headlines: Sequence[Headline]) -> int:
        new = [h for h in headlines if h.key not in self.rows]
        self.rows.update({h.key: h for h in new})
        return len(new)

    async def unscored(self, limit: int) -> list[Headline]:
        return [h for h in self.rows.values() if h.scorer is None][:limit]

    async def save_scores(self, headlines: Sequence[Headline]) -> None:
        self.rows.update({h.key: h for h in headlines})

    async def since(self, moment: datetime) -> list[Headline]:
        return [h for h in self.rows.values() if h.published_at >= moment]


class Scorer:
    @property
    def name(self) -> str:
        return "fake"

    async def score(self, headlines: Sequence[Headline]) -> list[Headline]:
        from dataclasses import replace  # noqa: PLC0415

        return [replace(h, impact=1, direction=0, scorer="fake") for h in headlines]


def _headline(key: str) -> Headline:
    return Headline(key=key, title=key, link="", source="t", published_at=EVENING)


async def test_headlines_are_deduplicated_and_scored_once() -> None:
    store = HeadlineStore()
    health = Health()
    refresh = RefreshHeadlines(
        feeds=(
            Feed("a", [_headline("x"), _headline("y")]),
            Feed("b", SourceUnavailableError("403")),
        ),
        store=store,
        scorer=Scorer(),
        health=health,
        config=DEFAULT_CONFIG,
    )
    first = await refresh()
    second = await refresh()
    assert (first.new, first.scored) == (2, 2)
    assert (second.new, second.scored) == (0, 0)
    assert {h.scorer for h in store.rows.values()} == {"fake"}
    assert health.records["news"][0] is FeedStatus.DEGRADED


class FlowSource:
    def __init__(self) -> None:
        self.asked: list[date] = []

    async def cash(self) -> list[FlowDay]:
        return [FlowDay(session=FRIDAY, fii_cash=-456.3, dii_cash=743.2)]

    async def positions(self, session: date) -> FlowDay | None:
        self.asked.append(session)
        return FlowDay(
            session=session,
            fii_fut_long=1,
            fii_fut_short=2,
            fii_call_long=1,
            fii_call_short=1,
            fii_put_long=1,
            fii_put_short=1,
        )


class FlowStore:
    def __init__(self, held: list[FlowDay]) -> None:
        self.held = held
        self.saved: list[FlowDay] = []

    async def save(self, days: Sequence[FlowDay]) -> None:
        self.saved += days

    async def load(self, since: date) -> list[FlowDay]:
        return [day for day in self.held if day.session >= since]


async def test_flow_refresh_only_fetches_sessions_it_does_not_hold() -> None:
    held = [
        FlowDay(
            session=date(2026, 12, 3),
            fii_fut_long=1,
            fii_fut_short=1,
            fii_call_long=1,
            fii_call_short=1,
            fii_put_long=1,
            fii_put_short=1,
        )
    ]
    source = FlowSource()
    store = FlowStore(held)
    health = Health()
    result = await RefreshFlows(
        source=source, store=store, health=health, clock=Clock(EVENING), config=DEFAULT_CONFIG
    )()
    # Friday evening: the session is Friday; Thursday is held; Wednesday is not.
    assert source.asked == [FRIDAY, date(2026, 12, 2)]
    assert result.oi_sessions == 2
    assert health.records["nse"][0] is FeedStatus.OK


class Quotes:
    def __init__(self, quotes: dict[str, tuple[float, float]]) -> None:
        self._quotes = quotes
        self.asked: list[str] = []

    async def quotes(self, symbols: Sequence[str]) -> dict[str, tuple[float, float]]:
        self.asked = list(symbols)
        return {s: q for s, q in self._quotes.items() if s in symbols}


async def test_preopen_capture_stores_discovered_prices_only() -> None:
    source = Quotes(
        {
            "NIFTY": (25_100.0, 25_000.0),
            "HDFCBANK": (1_000.0, 1_000.0),
            "RELIANCE": (1_500.0, 1_485.0),
        }
    )
    store = Readings()
    detail = await CapturePreOpen(
        source=source, store=store, weights=Weights(), clock=Clock(PREOPEN), config=DEFAULT_CONFIG
    )()
    assert source.asked[:2] == ["NIFTY", "SENSEX"]
    assert "HDFCBANK" in source.asked
    keys = {r.key: r for r in store.saved}
    # HDFCBANK still shows the close: not discovered yet, not stored.
    assert set(keys) == {"PRE_NIFTY", "PRE_RELIANCE"}
    assert keys["PRE_NIFTY"].chg_since_close == pytest.approx(0.4)
    assert detail.startswith("pre-open 2/")


async def test_preopen_capture_does_nothing_outside_the_window() -> None:
    source = Quotes({"NIFTY": (25_100.0, 25_000.0)})
    store = Readings()
    detail = await CapturePreOpen(
        source=source, store=store, weights=Weights(), clock=Clock(EVENING), config=DEFAULT_CONFIG
    )()
    assert detail == "outside the pre-open window"
    assert not store.saved and not source.asked
