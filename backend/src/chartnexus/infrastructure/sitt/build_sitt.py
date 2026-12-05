"""The single sanctioned bridge for the SITT context (ADR 0003).

``contexts/sitt/api/dependencies.py`` and the SITT runtime import only this
module. It is the one place that knows which adapter sits behind each SITT
port, and the only route from SITT to other contexts' data (broker connection
rows, the user's role). Market data only: nothing here reads orders or positions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from chartnexus.contexts.identity.domain.value_objects import Role, UserStatus
from chartnexus.contexts.sitt.application.adaptive import UpdateAdaptiveWeights
from chartnexus.contexts.sitt.application.bars import BackfillBars, RebuildDays
from chartnexus.contexts.sitt.application.chains import CaptureChains
from chartnexus.contexts.sitt.application.collect import CollectMacro
from chartnexus.contexts.sitt.application.context import ContextModules
from chartnexus.contexts.sitt.application.daily import RefreshDaily
from chartnexus.contexts.sitt.application.events import RefreshEvents, RefreshHeadlines
from chartnexus.contexts.sitt.application.flows import RefreshFlows
from chartnexus.contexts.sitt.application.overview import GetOverview
from chartnexus.contexts.sitt.application.ports import Clock, JobRunLog
from chartnexus.contexts.sitt.application.preopen import CapturePreOpen
from chartnexus.contexts.sitt.application.slots import SlotJobs
from chartnexus.contexts.sitt.application.snapshot import GetSnapshot, RecordSnapshot
from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG, SittConfig
from chartnexus.infrastructure.persistence.postgresql.repositories.identity.user_repository import (
    SqlAlchemyUserRepository,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.adaptive_weights_repository import (
    SqlAlchemyWeightsStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.bar_repository import (
    SqlAlchemyBarStore,
    SqlAlchemyDayRecordStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.chain_snap_repository import (
    SqlAlchemyChainStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.daily_bar_repository import (
    SqlAlchemyDailyBarStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.event_repository import (
    SqlAlchemyEventStore,
    SqlAlchemyHeadlineStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.flow_repository import (
    SqlAlchemyFlowStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.job_run_repository import (
    SqlAlchemyJobRunLog,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.macro_reading_repository import (
    SqlAlchemyMacroReadingStore,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.module_score_repository import (
    SqlAlchemyModuleStore,
)
from chartnexus.infrastructure.sitt.events.calendar_sources import (
    ForexFactoryCalendar,
    NseResultsCalendar,
)
from chartnexus.infrastructure.sitt.events.rss import FEEDS, RssFeed
from chartnexus.infrastructure.sitt.events.scorers import KeywordScorer
from chartnexus.infrastructure.sitt.flows.buildup import FuturesBoardBuildUp
from chartnexus.infrastructure.sitt.flows.nse_flows import NseFlowSource
from chartnexus.infrastructure.sitt.health import BrokerConnectionProbe, RedisHealthStore
from chartnexus.infrastructure.sitt.history import KiteMinuteHistory
from chartnexus.infrastructure.sitt.macro.fred_series import FredSeriesSource
from chartnexus.infrastructure.sitt.macro.gift_series import GiftSeriesSource
from chartnexus.infrastructure.sitt.macro.yahoo_series import YahooSeriesSource
from chartnexus.infrastructure.sitt.options.analytics import OptionsChainAnalytics
from chartnexus.infrastructure.sitt.options.chain_feed import MarketChainFeed
from chartnexus.infrastructure.sitt.preopen_quotes import MarketPreOpenSource
from chartnexus.infrastructure.sitt.weights import CatalogIndexWeights
from chartnexus.shared_kernel.types.identifiers import UserId


class SystemClock:
    """Implements ``sitt.Clock``. UTC; IST is applied by the domain."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class DatabaseAdminGate:
    """Implements ``sitt.AdminGate`` for the local-only manual job route.

    The page itself is open to every signed-in user. The role is read from
    Postgres every time; the access token's roles are not trusted.
    """

    def __init__(self, container: Any) -> None:
        self._container = container

    async def is_admin(self, user_id: UUID) -> bool:
        async with self._container.database.read_session() as session:
            user = await SqlAlchemyUserRepository(session).get(UserId(user_id))
        return user is not None and user.status is UserStatus.ACTIVE and user.has_role(Role.ADMIN)


@dataclass(frozen=True, slots=True)
class SittServices:
    overview: GetOverview
    collect_macro: CollectMacro
    refresh_daily: RefreshDaily
    adaptive_weights: UpdateAdaptiveWeights
    capture_chains: CaptureChains
    refresh_flows: RefreshFlows
    refresh_events: RefreshEvents
    refresh_headlines: RefreshHeadlines
    capture_preopen: CapturePreOpen
    backfill_bars: BackfillBars
    rebuild_days: RebuildDays
    event_store: SqlAlchemyEventStore
    snapshot: GetSnapshot
    record_snapshot: RecordSnapshot
    slots: SlotJobs
    gate: DatabaseAdminGate
    job_log: JobRunLog
    clock: Clock
    config: SittConfig
    #: ``POST /sitt/jobs/{job}/run`` answers only in the local environment.
    manual_jobs: bool


def build_sitt(container: Any, *, config: SittConfig = DEFAULT_CONFIG) -> SittServices:
    settings = container.settings.sitt
    clock = SystemClock()
    readings = SqlAlchemyMacroReadingStore(container.database)
    health = RedisHealthStore(container.redis)
    yahoo = YahooSeriesSource(
        container.http,
        sweep=config.sweep,
        daily=config.daily,
        timeout_seconds=settings.request_timeout_seconds,
    )
    sources = (
        GiftSeriesSource(container.http, container.redis),
        yahoo,
        FredSeriesSource(container.http, timeout_seconds=settings.request_timeout_seconds),
    )
    daily = SqlAlchemyDailyBarStore(container.database)
    weights = SqlAlchemyWeightsStore(container.database)
    chains = SqlAlchemyChainStore(container.database)
    flows = SqlAlchemyFlowStore(container.database)
    events = SqlAlchemyEventStore(container.database)
    headlines = SqlAlchemyHeadlineStore(container.database)
    index_weights = CatalogIndexWeights()
    timeout = settings.request_timeout_seconds
    refresh_flows = RefreshFlows(
        source=NseFlowSource(container.http, container.redis),
        store=flows,
        health=health,
        clock=clock,
        config=config,
    )
    refresh_events = RefreshEvents(
        sources=(
            ForexFactoryCalendar(
                container.http, currencies=config.events.currencies, timeout=timeout
            ),
            NseResultsCalendar(container.http, timeout=timeout),
        ),
        store=events,
        health=health,
        clock=clock,
    )
    refresh_headlines = RefreshHeadlines(
        feeds=tuple(RssFeed(container.http, name, url, timeout=timeout) for name, url in FEEDS),
        store=headlines,
        scorer=KeywordScorer(),
        health=health,
        config=config,
    )
    capture_preopen = CapturePreOpen(
        source=MarketPreOpenSource(container),
        store=readings,
        weights=index_weights,
        clock=clock,
        config=config,
    )
    bars = SqlAlchemyBarStore(container.database)
    day_records = SqlAlchemyDayRecordStore(container.database)
    backfill_bars = BackfillBars(
        source=KiteMinuteHistory(container), store=bars, health=health, clock=clock, config=config
    )
    rebuild_days = RebuildDays(
        bars=bars, records=day_records, daily=daily, clock=clock, config=config
    )
    snapshot = GetSnapshot(
        readings=readings,
        daily=daily,
        weights=weights,
        chains=chains,
        analytics=OptionsChainAnalytics(),
        clock=clock,
        config=config,
        context=ContextModules(
            readings=readings,
            chains=chains,
            flows=flows,
            buildups=FuturesBoardBuildUp(container.database),
            events=events,
            headlines=headlines,
            weights=index_weights,
            config=config,
        ),
        records=day_records,
    )
    capture_chains = CaptureChains(
        feed=MarketChainFeed(container, gamma=config.gamma),
        store=chains,
        health=health,
        clock=clock,
        config=config,
    )
    collect_macro = CollectMacro(
        sources=sources, store=readings, health=health, clock=clock, config=config
    )
    refresh_daily = RefreshDaily(source=yahoo, store=daily, clock=clock, config=config)
    adaptive_weights = UpdateAdaptiveWeights(
        intraday=(yahoo,), daily=daily, weights=weights, clock=clock, config=config
    )
    record_snapshot = RecordSnapshot(
        snapshots=snapshot, store=SqlAlchemyModuleStore(container.database)
    )
    return SittServices(
        overview=GetOverview(
            readings=readings,
            health=health,
            brokers=BrokerConnectionProbe(container),
            clock=clock,
            config=config,
        ),
        collect_macro=collect_macro,
        refresh_daily=refresh_daily,
        adaptive_weights=adaptive_weights,
        capture_chains=capture_chains,
        refresh_flows=refresh_flows,
        refresh_events=refresh_events,
        refresh_headlines=refresh_headlines,
        capture_preopen=capture_preopen,
        backfill_bars=backfill_bars,
        rebuild_days=rebuild_days,
        event_store=events,
        snapshot=snapshot,
        record_snapshot=record_snapshot,
        slots=SlotJobs(
            collect_macro=collect_macro,
            refresh_daily=refresh_daily,
            adaptive_weights=adaptive_weights,
            capture_chains=capture_chains,
            record_snapshot=record_snapshot,
            clock=clock,
            config=config,
            refresh_flows=refresh_flows,
            refresh_events=refresh_events,
            refresh_headlines=refresh_headlines,
            capture_preopen=capture_preopen,
            backfill_bars=backfill_bars,
            rebuild_days=rebuild_days,
        ),
        gate=DatabaseAdminGate(container),
        job_log=SqlAlchemyJobRunLog(container.database),
        clock=clock,
        config=config,
        manual_jobs=container.settings.environment.value == "local",
    )
