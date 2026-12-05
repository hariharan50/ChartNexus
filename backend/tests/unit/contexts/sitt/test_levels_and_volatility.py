"""CPR, pivots, previous week, VIX bands, realised vs implied, the Level Ladder."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pytest

from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.structure import compute_structure, previous_week
from chartnexus.contexts.sitt.domain.engines.volatility import VixInput, compute_volatility
from chartnexus.contexts.sitt.domain.ladder import build_ladder
from chartnexus.contexts.sitt.domain.result import Level, LevelKind

pytestmark = pytest.mark.unit

MONDAY = date(2026, 12, 7)
FRIDAY = date(2026, 12, 4)


def series(bars: list[DailyBar], key: str = "NIFTY") -> DailySeries:
    return DailySeries(key=key, bars=tuple(bars), source="test")


def test_cpr_and_pivots_from_the_previous_day() -> None:
    nifty = series([DailyBar(FRIDAY, 25677.65, 25802.65, 25457.15, 25698.90)])
    result = compute_structure(
        underlying="NIFTY",
        index=nifty,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.levels,
    )
    cpr = result.payload["cpr"]
    p = (25802.65 + 25457.15 + 25698.90) / 3
    bc = (25802.65 + 25457.15) / 2
    assert cpr["p"] == pytest.approx(p)
    assert cpr["bc"] == pytest.approx(min(bc, 2 * p - bc))
    assert cpr["tc"] == pytest.approx(max(bc, 2 * p - bc))
    assert cpr["width"] == "NARROW"  # 0.18% of P
    pivots = result.payload["pivots"]
    assert pivots["R1"] == pytest.approx(2 * p - 25457.15)
    assert pivots["S3"] == pytest.approx(25457.15 - 2 * (25802.65 - p))
    names = {lv.name for lv in result.levels}
    assert {"PDH", "PDL", "PDC", "CPR P", "R3", "S3"} <= names
    assert result.score is None and not result.stale


def test_today_is_not_yesterday_until_it_closes() -> None:
    nifty = series(
        [
            DailyBar(FRIDAY, 1, 110, 90, 100),
            DailyBar(MONDAY, 1, 200, 150, 180),  # Monday's live bar
        ]
    )
    result = compute_structure(
        underlying="NIFTY",
        index=nifty,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.levels,
    )
    assert result.payload["previous_day"]["day"] == FRIDAY.isoformat()


def test_previous_week_is_the_iso_week_before() -> None:
    bars = tuple(DailyBar(date(2026, 11, d), 1, 100 + d, 50 + d, 1) for d in range(23, 28))
    bars += (DailyBar(FRIDAY, 1, 500, 1, 1),)
    week = previous_week(bars, MONDAY)
    assert [bar.day for bar in week] == [FRIDAY]
    assert previous_week(bars, FRIDAY)[-1].day == date(2026, 11, 27)


def test_no_history_is_stale() -> None:
    result = compute_structure(
        underlying="NIFTY",
        index=None,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.levels,
    )
    assert result.stale and result.score is None


def _closes(values: list[float]) -> DailySeries:
    start = FRIDAY - timedelta(days=len(values) - 1)
    return series([DailyBar(start + timedelta(days=i), v, v, v, v) for i, v in enumerate(values)])


def test_vix_bands_from_the_previous_close() -> None:
    nifty = _closes([25000.0] * 10)
    vix = VixInput(16.0, datetime(2026, 12, 4, 10, tzinfo=UTC), "close")
    result = compute_volatility(
        underlying="NIFTY",
        index=nifty,
        vix=vix,
        vix_daily=None,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.volatility,
    )
    one = 25000 * 16 / 100 / math.sqrt(252)
    prices = {lv.name: lv.price for lv in result.levels}
    assert prices["VIX +1SD"] == pytest.approx(25000 + one)
    assert prices["VIX -2SD"] == pytest.approx(25000 - 2 * one)
    assert result.score is None
    assert result.payload["pricing"] == "RICH"  # zero realised vs 16 VIX
    assert result.confidence == pytest.approx(0.8)


def test_realised_above_vix_is_cheap() -> None:
    swings = [25000.0, 25750, 25000, 25750, 25000, 25750, 25000]  # ~3% daily
    vix = VixInput(12.0, datetime(2026, 12, 4, 10, tzinfo=UTC), "live")
    result = compute_volatility(
        underlying="NIFTY",
        index=_closes(swings),
        vix=vix,
        vix_daily=None,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.volatility,
    )
    assert result.payload["pricing"] == "CHEAP"
    assert result.confidence == 1.0


def test_an_old_vix_print_is_stale() -> None:
    vix = VixInput(16.0, datetime(2026, 11, 20, 10, tzinfo=UTC), "close")
    result = compute_volatility(
        underlying="NIFTY",
        index=_closes([25000.0] * 10),
        vix=vix,
        vix_daily=None,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.volatility,
    )
    assert result.stale and result.levels == ()


def test_ladder_merges_close_levels_and_counts_distinct_sources() -> None:
    levels = [
        Level(25100.0, "R1", LevelKind.RESISTANCE, "structure"),
        Level(25110.0, "VIX +1SD", LevelKind.BAND, "volatility"),  # within 0.1% of 25000 = 25
        Level(25115.0, "PDH", LevelKind.RESISTANCE, "structure"),
        Level(25300.0, "R2", LevelKind.RESISTANCE, "structure"),
        Level(25000.0, "PDC", LevelKind.PIVOT, "structure"),
        Level(24800.0, "S1", LevelKind.SUPPORT, "structure"),
    ]
    zones = build_ladder(levels, reference=25000.0, merge_pct=0.10)
    assert [zone.side for zone in zones] == ["above", "above", "at", "below"]
    merged = zones[1]
    assert (merged.low, merged.high) == (25100.0, 25115.0)
    assert merged.strength == 2
    assert merged.sources == ("structure", "volatility")
    assert zones[0].strength == 1


def test_ladder_of_nothing_is_empty() -> None:
    assert build_ladder([], reference=25000.0, merge_pct=0.1) == ()
