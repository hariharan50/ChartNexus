"""SITT repositories against the real dev database.

Each test uses its own series key or a date long before any real data, so it
never collides with what the SITT loop stores, and it deletes what it wrote.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
import sqlalchemy as sa

from chartnexus.bootstrap.settings import DatabaseSettings
from chartnexus.contexts.sitt.domain.chain import ChainLeg, ChainSnap
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.contexts.sitt.domain.events import CalendarEvent, EventKind, Headline, Impact
from chartnexus.contexts.sitt.domain.flows import FlowDay
from chartnexus.contexts.sitt.domain.intraday import DayLabel, DayRecord, MinuteBar, Shape
from chartnexus.contexts.sitt.domain.result import (
    Alert,
    Level,
    LevelKind,
    ModuleResult,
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
from chartnexus.infrastructure.persistence.postgresql.repositories.sitt.module_score_repository import (
    SqlAlchemyModuleStore,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database

pytestmark = pytest.mark.integration

DSN = "postgresql+asyncpg://chartnexus:chartnexus@localhost:5433/chartnexus"


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    db = Database.create(DatabaseSettings(url=DSN), use_pool=False)  # type: ignore[arg-type]
    yield db
    await db.dispose()


async def _delete(db: Database, statement: str, **params: object) -> None:
    async with db.session() as session:
        await session.execute(sa.text(statement), params)


async def test_daily_bars_upsert_and_load_from_a_start_date(database: Database) -> None:
    key = f"T{uuid.uuid4().hex[:10]}"
    store = SqlAlchemyDailyBarStore(database)
    start = date(2026, 1, 1)
    bars = tuple(DailyBar(start + timedelta(days=i), 1, 2, 0.5, float(i)) for i in range(5))
    try:
        await store.save([DailySeries(key=key, bars=bars, source="test")])
        # Yahoo revises the live bar: the second write wins, no duplicate.
        revised = DailyBar(bars[-1].day, 1, 3, 0.5, 99.0)
        await store.save([DailySeries(key=key, bars=(revised,), source="test")])
        loaded = await store.load({key: start + timedelta(days=2)})
        assert len(loaded) == 1
        assert [bar.close for bar in loaded[0].bars] == [2.0, 3.0, 99.0]
        assert loaded[0].bars[-1].high == 3
        fetched = await store.last_fetched()
        assert isinstance(fetched, datetime)
        assert await store.load({}) == []
    finally:
        await _delete(database, "delete from sitt_daily_bars where series = :key", key=key)


async def test_weights_latest_on_or_before(database: Database) -> None:
    store = SqlAlchemyWeightsStore(database)
    # Far before any real night batch, so a real row is never picked up.
    first, second = date(1901, 1, 1), date(1901, 1, 8)

    def weights(as_of: date, brent: float) -> AdaptiveWeights:
        return AdaptiveWeights(
            as_of=as_of,
            weights={"BRENT": brent, "DXY": 1 - brent},
            correlations={"BRENT": -0.4, "DXY": None},
            samples={"BRENT": 20, "DXY": 3},
            driver="BRENT",
        )

    try:
        await store.save(weights(first, 0.6))
        await store.save(weights(second, 0.7))
        await store.save(weights(second, 0.8))  # a re-run replaces that night
        assert await store.latest(date(1900, 12, 31)) is None
        got = await store.latest(date(1901, 1, 5))
        assert got is not None and got.as_of == first
        got = await store.latest(date(1901, 2, 1))
        assert got is not None
        assert got.weights["BRENT"] == pytest.approx(0.8)
        assert got.correlations == {"BRENT": -0.4, "DXY": None}
        assert got.samples == {"BRENT": 20, "DXY": 3}
    finally:
        await _delete(
            database, "delete from sitt_adaptive_weights where as_of in (:a, :b)", a=first, b=second
        )


async def test_module_scores_keep_one_row_per_slot_run(database: Database) -> None:
    store = SqlAlchemyModuleStore(database)
    day = date(1901, 1, 1)
    slot = f"t-{uuid.uuid4().hex[:8]}"

    def result(score: float) -> ModuleResult:
        return ModuleResult(
            module="macro",
            trade_date=day,
            run_slot=slot,
            underlying="ALL",
            score=score,
            label="NEUTRAL",
            confidence=0.5,
            stale=False,
            data_ts=None,
            items=({"key": "BRENT", "score": 1.0},),
            levels=(Level(100.0, "R1", LevelKind.RESISTANCE, "structure"),),
            alerts=(Alert("CRUDE_SHOCK", "Brent +2.5%"),),
            payload={"formula": "x"},
        )

    try:
        await store.save([result(10.0)])
        await store.save([result(20.0)])
        async with database.read_session() as session:
            rows = (
                await session.execute(
                    sa.text("select score, payload from sitt_module_scores where run_slot = :slot"),
                    {"slot": slot},
                )
            ).all()
        assert len(rows) == 1
        score, payload = rows[0]
        assert score == 20.0
        assert payload["levels"][0] == {
            "price": 100.0,
            "name": "R1",
            "kind": "resistance",
            "source": "structure",
        }
        assert payload["alerts"][0]["code"] == "CRUDE_SHOCK"
        assert payload["detail"] == {"formula": "x"}
    finally:
        await _delete(database, "delete from sitt_module_scores where run_slot = :slot", slot=slot)


async def test_chain_snaps_round_trip_and_pick_the_latest(database: Database) -> None:
    underlying = f"T{uuid.uuid4().hex[:10]}"
    store = SqlAlchemyChainStore(database)
    first = ChainSnap(
        underlying=underlying,
        expiry=date(1901, 1, 8),
        captured_at=datetime(1901, 1, 4, 10, tzinfo=UTC),
        spot=25000.0,
        future=25040.5,
        lot_size=75,
        source="live",
        role="near",
        legs=(
            ChainLeg(25000.0, "CE", 1_000, 50, 120.5, 12.3, 10),
            ChainLeg(25000.0, "PE", 2_000, -40, None, None, 0),
        ),
    )
    later = replace(first, captured_at=datetime(1901, 1, 7, 10, tzinfo=UTC), spot=25100.0)
    other = replace(
        later, expiry=date(1901, 1, 15), captured_at=datetime(1901, 1, 7, 11, tzinfo=UTC)
    )
    try:
        await store.save(first)
        await store.save(first)  # the same capture twice is one row
        await store.save(later)
        await store.save(other)
        assert await store.latest(underlying, "near") == other
        assert await store.latest(underlying, "near", expiry=date(1901, 1, 8)) == later
        assert await store.latest(underlying, "near", before=later.captured_at) == first
        assert await store.latest(underlying, "monthly") is None
        async with database.read_session() as session:
            count = await session.scalar(
                sa.text("select count(*) from sitt_chain_snaps where underlying = :u"),
                {"u": underlying},
            )
        assert count == 3
    finally:
        await _delete(database, "delete from sitt_chain_snaps where underlying = :u", u=underlying)


async def test_flows_upsert_without_losing_known_fields(database: Database) -> None:
    # 1999: far from any real session SITT stores.
    day = date(1999, 1, 4)
    store = SqlAlchemyFlowStore(database)
    try:
        await store.save([FlowDay(session=day, fii_cash=-456.3, dii_cash=743.2)])
        await store.save([FlowDay(session=day, fii_fut_long=41_451, fii_fut_short=130_657)])
        loaded = [d for d in await store.load(day) if d.session == day]
        assert len(loaded) == 1
        got = loaded[0]
        # The OI publication did not carry cash: the stored cash survives.
        assert (got.fii_cash, got.dii_cash) == (-456.3, 743.2)
        assert (got.fii_fut_long, got.fii_fut_short) == (41_451, 130_657)
        assert got.fii_call_long is None
    finally:
        await _delete(database, "DELETE FROM sitt_flows WHERE session = :day", day=day)


async def test_events_are_replaced_per_source_from_a_date(database: Database) -> None:
    source = f"t{uuid.uuid4().hex[:12]}"
    store = SqlAlchemyEventStore(database)

    def event(day: date, title: str) -> CalendarEvent:
        return CalendarEvent(
            day=day,
            title=title,
            country="USD",
            impact=Impact.HIGH,
            kind=EventKind.MACRO,
            source=source,
            at=datetime.combine(day, datetime.min.time(), UTC),
        )

    old, kept, new = date(1999, 2, 1), date(1999, 2, 8), date(1999, 2, 9)
    try:
        await store.replace(source, [event(old, "old"), event(kept, "stale copy")], since=old)
        await store.replace(source, [event(kept, "fresh"), event(new, "new")], since=kept)
        titles = [e.title for e in await store.between(old, new) if e.source == source]
        assert titles == ["old", "fresh", "new"]
        assert await store.last_refreshed(source) is not None
        assert await store.remove(source, new, "new") == 1
        assert [e.title for e in await store.between(new, new) if e.source == source] == []
    finally:
        await _delete(database, "DELETE FROM sitt_events WHERE source = :source", source=source)


async def test_headlines_insert_once_then_take_scores(database: Database) -> None:
    store = SqlAlchemyHeadlineStore(database)
    stamp = datetime(1999, 3, 1, 4, 0, tzinfo=UTC)
    keys = [f"test-{uuid.uuid4().hex}" for _ in range(2)]
    headlines = [
        Headline(
            key=key,
            title=f"t {key}",
            link="https://example.test",
            source="test",
            published_at=stamp,
        )
        for key in keys
    ]
    try:
        assert await store.add(headlines) == 2
        assert await store.add(headlines) == 0
        scored = replace(headlines[0], impact=3, direction=-1, reason="rbi", scorer="keywords")
        await store.save_scores([scored])
        mine = {h.key: h for h in await store.since(stamp) if h.key in keys}
        assert (mine[keys[0]].impact, mine[keys[0]].direction, mine[keys[0]].scorer) == (
            3,
            -1,
            "keywords",
        )
        assert mine[keys[1]].scorer is None
    finally:
        for key in keys:
            await _delete(database, "DELETE FROM sitt_headlines WHERE key = :key", key=key)


async def test_minute_bars_insert_once_and_group_by_ist_session(database: Database) -> None:
    symbol = f"T{uuid.uuid4().hex[:8]}"
    store = SqlAlchemyBarStore(database)
    # 09:15 and 15:29 IST on 4 Dec, 09:15 IST on 7 Dec (UTC times).
    stamps = [
        datetime(2026, 12, 4, 3, 45, tzinfo=UTC),
        datetime(2026, 12, 4, 9, 59, tzinfo=UTC),
        datetime(2026, 12, 7, 3, 45, tzinfo=UTC),
    ]
    bars = [MinuteBar(ts=ts, open=1.0, high=2.0, low=0.5, close=1.5) for ts in stamps]
    try:
        assert await store.span(symbol) is None
        assert await store.save(symbol, bars, source="kite") == 3
        assert await store.save(symbol, bars[1:], source="kite") == 0  # already held
        assert await store.span(symbol) == (stamps[0], stamps[2])
        assert await store.days(symbol, date(2026, 12, 1)) == [date(2026, 12, 4), date(2026, 12, 7)]
        assert await store.days(symbol, date(2026, 12, 5)) == [date(2026, 12, 7)]
        loaded = await store.load(symbol, stamps[0], stamps[1])
        assert [b.ts for b in loaded] == stamps[:2]
        assert loaded[0].close == 1.5
    finally:
        await _delete(database, "DELETE FROM sitt_bars_1m WHERE symbol = :s", s=symbol)


async def test_day_records_upsert_by_session(database: Database) -> None:
    underlying = f"T{uuid.uuid4().hex[:8]}"
    store = SqlAlchemyDayRecordStore(database)
    record = DayRecord(
        underlying=underlying,
        day=date(2026, 12, 4),
        open=100.0,
        high=110.0,
        low=95.0,
        close=108.0,
        prev_close=99.0,
        ib_high=104.0,
        ib_low=98.0,
        poc=102.5,
        vah=105.0,
        val=100.0,
        shape=Shape.B,
        label=DayLabel.TRAP,
        prev_vix=14.2,
        cpr_width_pct=None,
        expiry=True,
        filled_1030=None,
        filled_close=False,
        bars=375,
    )
    try:
        await store.save([record])
        await store.save([replace(record, label=DayLabel.TREND, shape=Shape.TREND)])
        loaded = await store.load(underlying, date(2026, 12, 1))
        assert loaded == [replace(record, label=DayLabel.TREND, shape=Shape.TREND)]
        assert await store.load(underlying, date(2026, 12, 5)) == []
    finally:
        await _delete(database, "DELETE FROM sitt_day_records WHERE underlying = :u", u=underlying)
