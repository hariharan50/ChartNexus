"""The snapshot use case: stored inputs only, one macro row, a short cache."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.application.snapshot import GetSnapshot, RecordSnapshot
from chartnexus.contexts.sitt.domain.chain import ChainFacts, ChainSnap
from chartnexus.contexts.sitt.domain.config import (
    DEFAULT_CONFIG,
    INDICATORS_BY_KEY,
    IST,
    GammaConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.contexts.sitt.domain.readings import MacroReading
from chartnexus.contexts.sitt.domain.result import ModuleResult

pytestmark = pytest.mark.unit

FRIDAY = date(2026, 12, 4)
# Friday evening: the session ahead is Monday.
NOW = datetime.combine(FRIDAY, time(19, 0), tzinfo=IST)


class FixedClock:
    def now(self) -> datetime:
        return NOW


class Readings:
    def __init__(self, items: list[MacroReading]) -> None:
        self.items = items
        self.calls = 0

    async def save(self, readings: Sequence[MacroReading]) -> None:  # pragma: no cover
        raise AssertionError

    async def latest(self) -> list[MacroReading]:
        self.calls += 1
        return self.items


class Daily:
    def __init__(self, series: list[DailySeries]) -> None:
        self.series = series

    async def save(self, series: Sequence[DailySeries]) -> None:  # pragma: no cover
        raise AssertionError

    async def load(self, since: Mapping[str, date]) -> list[DailySeries]:
        return [s for s in self.series if s.key in since]

    async def last_fetched(self) -> datetime | None:  # pragma: no cover
        return None


class NoWeights:
    async def save(self, weights: AdaptiveWeights) -> None:  # pragma: no cover
        raise AssertionError

    async def latest(self, on_or_before: date) -> AdaptiveWeights | None:
        return None


MONDAY = date(2026, 12, 7)


def facts(spot: float = 25000.0) -> ChainFacts:
    return ChainFacts(
        underlying="NIFTY",
        expiry=date(2026, 12, 8),
        captured_at=NOW - timedelta(hours=3),
        spot=spot,
        source="live",
        step=50.0,
        atm=25000.0,
        years=4 / 365,
        net_gex=120.0,
        abs_gex=900.0,
        iv_coverage=1.0,
        flip=24800.0,
        call_wall=25300.0,
        put_wall=24700.0,
        max_call_oi_strike=25300.0,
        max_put_oi_strike=24700.0,
        call_wall_oi_change=1000,
        put_wall_oi_change=2000,
        max_pain=25000.0,
        pcr=1.0,
        pcr_near=1.0,
        call_oi_change_near=100,
        put_oi_change_near=100,
        oi_change_basis="previous session",
        straddle=300.0,
        atm_iv=12.0,
        put25_iv=14.0,
        call25_iv=11.0,
        profile=(),
    )


class Chains:
    """Only NIFTY has a chain: captured at 16:00 Friday, after the close."""

    def __init__(self, *, with_nifty: bool) -> None:
        self.with_nifty = with_nifty

    async def save(self, snap: ChainSnap) -> None:  # pragma: no cover
        raise AssertionError

    async def latest(
        self,
        underlying: str,
        role: str,
        *,
        before: datetime | None = None,
        expiry: date | None = None,
    ) -> ChainSnap | None:
        if not self.with_nifty or underlying != "NIFTY" or role != "near" or before:
            return None
        return ChainSnap(
            underlying="NIFTY",
            expiry=date(2026, 12, 8),
            captured_at=NOW - timedelta(hours=3),
            spot=25000.0,
            future=None,
            lot_size=75,
            source="live",
            role="near",
            legs=(),
        )


class Analytics:
    def analyse(
        self, snap: ChainSnap, config: GammaConfig, *, baseline: ChainSnap | None = None
    ) -> ChainFacts:
        return facts(snap.spot)


class Modules:
    def __init__(self) -> None:
        self.saved: list[ModuleResult] = []

    async def save(self, results: Sequence[ModuleResult]) -> None:
        self.saved.extend(results)


def index(key: str, close: float) -> DailySeries:
    bars = tuple(
        DailyBar(FRIDAY - timedelta(days=i), close, close * 1.01, close * 0.99, close)
        for i in range(10, -1, -1)
    )
    return DailySeries(key=key, bars=bars, source="test")


def build(*, with_chain: bool = False) -> tuple[GetSnapshot, Readings]:
    brent = MacroReading(
        key="BRENT",
        value=80.0,
        data_ts=NOW - timedelta(minutes=5),
        chg_since_close=-1.0,
        unit=INDICATORS_BY_KEY["BRENT"].unit,
        zscore=None,
        source="test",
        stale=False,
    )
    readings = Readings([brent])
    snapshots = GetSnapshot(
        readings=readings,
        daily=Daily([index("NIFTY", 25000), index("SENSEX", 82000), index("INDIAVIX", 15)]),
        weights=NoWeights(),
        chains=Chains(with_nifty=with_chain),
        analytics=Analytics(),
        clock=FixedClock(),
        config=DEFAULT_CONFIG,
    )
    return snapshots, readings


async def test_a_snapshot_has_every_module_and_a_ladder() -> None:
    snapshots, _ = build()
    snapshot = await snapshots("NIFTY")
    assert snapshot.trade_date == date(2026, 12, 7)
    assert snapshot.reference == 25000
    assert snapshot.reference_day == FRIDAY
    assert [m.module for m in snapshot.modules] == [
        "bias",
        "macro",
        "gamma",
        "volatility",
        "structure",
    ]
    by = {m.module: m for m in snapshot.modules}
    assert by["macro"].score is not None and by["macro"].score > 0
    assert by["gamma"].stale  # no chain captured
    assert by["gamma"].score is None
    assert not by["volatility"].stale  # VIX from Friday's close
    # The Master Bias runs on what is fresh: macro and the structure lean.
    assert by["bias"].payload["dropped"][:1] == ["gamma"]
    assert snapshot.ladder
    assert {zone.side for zone in snapshot.ladder} >= {"above", "below"}


async def test_a_post_close_chain_feeds_gamma_volatility_and_the_ladder() -> None:
    snapshots, _ = build(with_chain=True)
    snapshot = await snapshots("NIFTY")
    by = {m.module: m for m in snapshot.modules}
    gamma, volatility = by["gamma"], by["volatility"]
    assert snapshot.trade_date == MONDAY
    assert not gamma.stale and gamma.score is not None
    assert volatility.payload["straddle"]["trading_days"] == 2  # Mon and Tue
    labels = {level.name for zone in snapshot.ladder for level in zone.levels}
    assert {"Call wall", "Put wall", "Gamma flip", "Straddle +1d"} <= labels
    sensex = await snapshots("SENSEX")
    assert {m.module: m for m in sensex.modules}["gamma"].stale


async def test_reads_are_cached_briefly() -> None:
    snapshots, readings = build()
    await snapshots("NIFTY")
    await snapshots("NIFTY")
    assert readings.calls == 1
    snapshots.forget()
    await snapshots("NIFTY")
    assert readings.calls == 2


async def test_recording_stores_the_market_wide_macro_once() -> None:
    snapshots, _ = build()
    store = Modules()
    stored = await RecordSnapshot(snapshots=snapshots, store=store)("night_batch")
    keys = sorted((r.module, r.underlying) for r in store.saved)
    assert stored == 9
    assert keys == [
        ("bias", "NIFTY"),
        ("bias", "SENSEX"),
        ("gamma", "NIFTY"),
        ("gamma", "SENSEX"),
        ("macro", "ALL"),
        ("structure", "NIFTY"),
        ("structure", "SENSEX"),
        ("volatility", "NIFTY"),
        ("volatility", "SENSEX"),
    ]
    assert {r.run_slot for r in store.saved} == {"night_batch"}
