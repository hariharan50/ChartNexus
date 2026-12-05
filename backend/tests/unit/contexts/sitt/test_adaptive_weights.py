"""Adaptive MPI weights: gaps, overnight moves, the weight formula and the driver."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from chartnexus.contexts.sitt.domain.clock import at_ist
from chartnexus.contexts.sitt.domain.config import (
    DEFAULT_CONFIG,
    INDIA_CLOSE,
    INDICATORS_BY_KEY,
    SESSION_OPEN,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar
from chartnexus.contexts.sitt.domain.engines.adaptive_weights import (
    compute_adaptive_weights,
    nifty_gaps,
    overnight_changes,
)
from chartnexus.contexts.sitt.domain.readings import Point

pytestmark = pytest.mark.unit

BASE = dict(DEFAULT_CONFIG.macro.base_weights)


def test_gap_is_open_vs_previous_close() -> None:
    bars = [
        DailyBar(date(2026, 12, 3), 1, 1, 1, 100.0),
        DailyBar(date(2026, 12, 4), 101.0, 1, 1, 1),
    ]
    assert nifty_gaps(bars) == {date(2026, 12, 4): pytest.approx(1.0)}


def test_overnight_change_runs_from_the_india_close_to_the_open() -> None:
    brent = INDICATORS_BY_KEY["BRENT"]
    thursday, friday = date(2026, 12, 3), date(2026, 12, 4)
    points = [
        Point(at_ist(thursday, INDIA_CLOSE), 100.0),
        Point(at_ist(friday, SESSION_OPEN) - timedelta(minutes=10), 102.0),
        Point(at_ist(friday, SESSION_OPEN) + timedelta(minutes=10), 150.0),  # after the open
    ]
    assert overnight_changes(brent, points, [thursday, friday]) == {friday: pytest.approx(2.0)}


def _days(n: int) -> list[date]:
    return [date(2026, 10, 1) + timedelta(days=i) for i in range(n)]


def test_weights_follow_correlation_and_name_a_driver() -> None:
    days = _days(20)
    gaps = {day: float(i % 5 - 2) for i, day in enumerate(days)}
    changes = {
        "BRENT": {day: -2 * gaps[day] for day in days},  # perfectly (inversely) correlated
        "DXY": {day: float(i % 3) for i, day in enumerate(days)},  # weakly related
    }
    result = compute_adaptive_weights(
        base=BASE, changes=changes, gaps=gaps, as_of=days[-1], config=DEFAULT_CONFIG.adaptive
    )
    assert result.correlations["BRENT"] == pytest.approx(-1.0)
    assert result.driver == "BRENT"
    assert sum(result.weights.values()) == pytest.approx(1.0)
    # No history for US10Y: kept at base (factor 1.0), not guessed.
    assert result.correlations["US10Y"] is None
    raw_brent = BASE["BRENT"] * 1.5
    raw_us10y = BASE["US10Y"] * 1.0
    assert result.weights["BRENT"] / result.weights["US10Y"] == pytest.approx(raw_brent / raw_us10y)


def test_too_few_samples_keep_the_base_weights() -> None:
    days = _days(5)
    gaps = {day: float(i) for i, day in enumerate(days)}
    result = compute_adaptive_weights(
        base=BASE,
        changes={"BRENT": dict(gaps)},
        gaps=gaps,
        as_of=days[-1],
        config=DEFAULT_CONFIG.adaptive,
    )
    total = sum(BASE.values())
    assert result.weights == pytest.approx({k: v / total for k, v in BASE.items()})
    assert result.driver is None
