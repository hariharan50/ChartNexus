"""What SITT needs from the outside world. Adapters live in ``infrastructure/sitt``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from chartnexus.contexts.sitt.domain.chain import ChainFacts, ChainSnap
from chartnexus.contexts.sitt.domain.config import GammaConfig, IndicatorSpec
from chartnexus.contexts.sitt.domain.daily import DailySeries
from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.contexts.sitt.domain.events import CalendarEvent, Headline
from chartnexus.contexts.sitt.domain.flows import BuildUp, FlowDay
from chartnexus.contexts.sitt.domain.health import FeedHealth, FeedStatus
from chartnexus.contexts.sitt.domain.intraday import DayRecord, MinuteBar
from chartnexus.contexts.sitt.domain.readings import MacroReading, Series
from chartnexus.contexts.sitt.domain.result import ModuleResult


class MacroSeriesSource(Protocol):
    """One provider of macro/global price series (Yahoo, FRED)."""

    @property
    def name(self) -> str: ...

    def supports(self, spec: IndicatorSpec) -> bool: ...

    async def series(self, spec: IndicatorSpec) -> Series:
        """Oldest first. Raises ``SourceUnavailableError`` when it can't answer."""
        ...


class DailySeriesSource(Protocol):
    """Daily OHLC bars for one symbol (Yahoo)."""

    async def daily(self, key: str, symbol: str) -> DailySeries:
        """Oldest first. Raises ``SourceUnavailableError`` when it can't answer."""
        ...


class DailyStore(Protocol):
    async def save(self, series: Sequence[DailySeries]) -> None: ...

    async def load(self, since: Mapping[str, date]) -> list[DailySeries]:
        """Bars on or after ``since[key]`` for each key asked for."""
        ...

    async def last_fetched(self) -> datetime | None: ...


class WeightsStore(Protocol):
    async def save(self, weights: AdaptiveWeights) -> None: ...

    async def latest(self, on_or_before: date) -> AdaptiveWeights | None: ...


class ModuleStore(Protocol):
    async def save(self, results: Sequence[ModuleResult]) -> None: ...


class ChainFeed(Protocol):
    """Live option chains from the market-wide broker feed. Read-only market data."""

    async def expiries(self, underlying: str) -> tuple[date, ...]:
        """Listed expiries, nearest first; empty when they can't be listed."""
        ...

    async def chain(self, underlying: str, expiry: date | None) -> ChainSnap:
        """A live chain (``expiry=None`` → the nearest). Raises
        ``SourceUnavailableError`` when no live broker can answer: a simulated
        chain is never returned."""
        ...


class ChainStore(Protocol):
    async def save(self, snap: ChainSnap) -> None: ...

    async def latest(
        self,
        underlying: str,
        role: str,
        *,
        before: datetime | None = None,
        expiry: date | None = None,
    ) -> ChainSnap | None: ...


class ChainAnalytics(Protocol):
    """Reads exposure, walls, flip, max pain, PCR and IVs off a chain (pure)."""

    def analyse(
        self, snap: ChainSnap, config: GammaConfig, *, baseline: ChainSnap | None = None
    ) -> ChainFacts:
        """``baseline``: the same expiry's chain from the previous session, for
        the OI change. Without it the broker's change is used only if it is
        not all zeros (Kite reports 0 when it has no baseline)."""
        ...


class ReadingStore(Protocol):
    async def save(self, readings: Sequence[MacroReading]) -> None: ...

    async def latest(self) -> list[MacroReading]:
        """The newest reading per indicator."""
        ...

    async def history(self, key: str, since: datetime) -> list[MacroReading]:
        """Every stored reading of ``key`` taken at or after ``since``, oldest first."""
        ...


class IndexWeights(Protocol):
    """Index constituent weights (percent), from the catalog's table."""

    def weights(self, underlying: str) -> dict[str, float]: ...


class FlowSource(Protocol):
    """NSE institutional flows. Never simulated: an unreachable NSE is an empty answer."""

    async def cash(self) -> list[FlowDay]:
        """FII/DII cash for the sessions this source can see, oldest first."""
        ...

    async def positions(self, session: date) -> FlowDay | None:
        """FII participant-wise OI for one session, or ``None`` if unpublished."""
        ...


class FlowStore(Protocol):
    async def save(self, days: Sequence[FlowDay]) -> None:
        """Upsert by session; a missing field never overwrites a known one."""
        ...

    async def load(self, since: date) -> list[FlowDay]: ...


class BuildUpSource(Protocol):
    async def latest(self, underlying: str) -> BuildUp | None: ...


class EventSource(Protocol):
    @property
    def name(self) -> str: ...

    async def fetch(self) -> list[CalendarEvent]:
        """Raises ``SourceUnavailableError`` when the source can't answer."""
        ...


class EventStore(Protocol):
    async def replace(self, source: str, events: Sequence[CalendarEvent], *, since: date) -> None:
        """Replace ``source``'s events on or after ``since`` with ``events``."""
        ...

    async def between(self, start: date, end: date) -> list[CalendarEvent]: ...

    async def last_refreshed(self, source: str) -> datetime | None: ...


class HeadlineFeed(Protocol):
    @property
    def name(self) -> str: ...

    async def fetch(self) -> list[Headline]: ...


class HeadlineStore(Protocol):
    async def add(self, headlines: Sequence[Headline]) -> int:
        """Insert unseen headlines; returns how many were new."""
        ...

    async def unscored(self, limit: int) -> list[Headline]: ...

    async def save_scores(self, headlines: Sequence[Headline]) -> None: ...

    async def since(self, moment: datetime) -> list[Headline]: ...


class HeadlineScorer(Protocol):
    """Scores headlines for Indian equities. Titles are untrusted text."""

    @property
    def name(self) -> str: ...

    async def score(self, headlines: Sequence[Headline]) -> list[Headline]: ...


class PreOpenSource(Protocol):
    """Pre-open equilibrium prices from the market feed (09:00-09:08)."""

    async def quotes(self, symbols: Sequence[str]) -> dict[str, tuple[float, float]]:
        """``symbol → (price, previous close)`` for what the broker answered."""
        ...


class MinuteBarSource(Protocol):
    """1-minute index history from the market feed (Kite only)."""

    @property
    def max_span_days(self) -> int:
        """The longest span one ``history`` call should cover."""
        ...

    async def history(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]:
        """Raises ``SourceUnavailableError`` without a usable Kite connection."""
        ...


class BarStore(Protocol):
    async def save(self, underlying: str, bars: Sequence[MinuteBar], *, source: str) -> int:
        """Insert bars not already stored; returns how many were new."""
        ...

    async def span(self, underlying: str) -> tuple[datetime, datetime] | None:
        """Oldest and newest stored bar times, or ``None``."""
        ...

    async def load(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]: ...

    async def days(self, underlying: str, since: date) -> list[date]:
        """IST session dates that have bars, oldest first."""
        ...


class DayRecordStore(Protocol):
    async def save(self, records: Sequence[DayRecord]) -> None:
        """Upsert by (underlying, day)."""
        ...

    async def load(self, underlying: str, since: date) -> list[DayRecord]: ...


class HealthStore(Protocol):
    async def record(self, source: str, status: FeedStatus, detail: str = "") -> None: ...

    async def all(self) -> list[FeedHealth]: ...


class BrokerFeedProbe(Protocol):
    """Which broker connections could feed market data right now. Read-only."""

    async def status(self) -> list[FeedHealth]: ...


class JobRunLog(Protocol):
    async def started(self, job: str, trade_date: date, started_at: datetime) -> UUID: ...

    async def finished(
        self, run_id: UUID, *, status: str, finished_at: datetime, detail: str = ""
    ) -> None: ...


class AdminGate(Protocol):
    async def is_admin(self, user_id: UUID) -> bool: ...


class Clock(Protocol):
    def now(self) -> datetime: ...
