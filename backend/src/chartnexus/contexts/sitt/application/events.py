"""Refresh the event calendar and the scored headlines (Event Radar)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from chartnexus.contexts.sitt.application.ports import (
    Clock,
    EventSource,
    EventStore,
    HeadlineFeed,
    HeadlineScorer,
    HeadlineStore,
    HealthStore,
)
from chartnexus.contexts.sitt.domain.config import IST, SittConfig
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import FeedStatus, status_for

CALENDAR_HEALTH = "calendar"
NEWS_HEALTH = "news"
#: The weekly calendar feeds change rarely and ask not to be polled hard.
_CALENDAR_EVERY = timedelta(hours=6)


@dataclass(frozen=True, slots=True)
class EventRefresh:
    refreshed: tuple[str, ...]
    skipped: tuple[str, ...]
    failed: dict[str, str] = field(default_factory=dict)

    def describe(self) -> str:
        return f"calendar {list(self.refreshed)} ok, failed={sorted(self.failed)}"


class RefreshEvents:
    def __init__(
        self,
        *,
        sources: Sequence[EventSource],
        store: EventStore,
        health: HealthStore,
        clock: Clock,
    ) -> None:
        self._sources = tuple(sources)
        self._store = store
        self._health = health
        self._clock = clock

    async def __call__(self, *, force: bool = False) -> EventRefresh:
        now = self._clock.now()
        refreshed: list[str] = []
        skipped: list[str] = []
        failed: dict[str, str] = {}
        for source in self._sources:
            last = await self._store.last_refreshed(source.name)
            if not force and last is not None and now - last < _CALENDAR_EVERY:
                skipped.append(source.name)
                continue
            try:
                events = await source.fetch()
            except SourceUnavailableError as exc:
                failed[source.name] = str(exc)
                continue
            await self._store.replace(
                source.name, events, since=now.astimezone(IST).date() - timedelta(days=7)
            )
            refreshed.append(source.name)
        if refreshed or failed:
            status = status_for(len(refreshed), len(failed))
            await self._health.record(
                CALENDAR_HEALTH, status, f"{len(refreshed)} ok, {len(failed)} failed"
            )
        return EventRefresh(tuple(refreshed), tuple(skipped), failed)


@dataclass(frozen=True, slots=True)
class HeadlineRefresh:
    new: int
    scored: int
    scorer: str

    def describe(self) -> str:
        return f"headlines {self.new} new, {self.scored} scored ({self.scorer})"


class RefreshHeadlines:
    def __init__(
        self,
        *,
        feeds: Sequence[HeadlineFeed],
        store: HeadlineStore,
        scorer: HeadlineScorer,
        health: HealthStore,
        config: SittConfig,
    ) -> None:
        self._feeds = tuple(feeds)
        self._store = store
        self._scorer = scorer
        self._health = health
        self._config = config

    async def __call__(self) -> HeadlineRefresh:
        new = 0
        ok = failed = 0
        for feed in self._feeds:
            try:
                headlines = await feed.fetch()
            except SourceUnavailableError:
                failed += 1
                continue
            ok += 1
            new += await self._store.add(headlines)
        pending = await self._store.unscored(self._config.events.score_batch)
        scored = await self._scorer.score(pending) if pending else []
        if scored:
            await self._store.save_scores(scored)
        status = status_for(ok, failed)
        await self._health.record(
            NEWS_HEALTH,
            status if status is not FeedStatus.UNKNOWN else FeedStatus.DOWN,
            f"{ok} feeds ok, {failed} failed, {len(scored)} scored by {self._scorer.name}",
        )
        return HeadlineRefresh(new=new, scored=len(scored), scorer=self._scorer.name)
