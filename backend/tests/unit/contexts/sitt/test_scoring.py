"""SITT's shared scoring arithmetic, against the spec's own tables (SPEC §5.B)."""

from __future__ import annotations

import pytest

from chartnexus.contexts.sitt.domain.config import CHANGE_BANDS, BandTable
from chartnexus.contexts.sitt.domain.scoring import (
    band_score,
    rescale,
    sma_trend,
    stdev,
    zscore,
)

pytestmark = pytest.mark.unit

BRENT = CHANGE_BANDS["BRENT"]
US10Y = CHANGE_BANDS["US10Y"]
USDINR = CHANGE_BANDS["USDINR"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (2.5, -2),  # > +2.0 -> -2
        (2.0, -1),  # boundary belongs to the milder band
        (1.6, -1),  # +0.75..+2.0 -> -1
        (0.75, 0),  # within +-0.75 -> 0
        (0.0, 0),
        (-0.75, 0),
        (-1.0, 1),  # -0.75..-2.0 -> +1
        (-2.01, 2),  # < -2.0 -> +2
    ],
)
def test_brent_change_score_follows_the_spec_table(change: float, expected: int) -> None:
    assert band_score(change, BRENT, up_is_bearish=True) == expected


@pytest.mark.parametrize(
    ("bps", "expected"), [(9.0, -2), (8.0, -1), (4.0, -1), (3.0, 0), (-5.0, 1), (-9.0, 2)]
)
def test_us_yield_bps_score(bps: float, expected: int) -> None:
    assert band_score(bps, US10Y, up_is_bearish=True) == expected


@pytest.mark.parametrize(
    ("pct", "expected"), [(0.21, -1), (0.31, -2), (0.10, 0), (-0.2, 1), (-0.5, 2)]
)
def test_usdinr_score(pct: float, expected: int) -> None:
    assert band_score(pct, USDINR, up_is_bearish=True) == expected


def test_an_up_is_bullish_indicator_flips_the_sign() -> None:
    table = BandTable(flat=0.5, strong=1.5)
    assert band_score(2.0, table, up_is_bearish=False) == 2
    assert band_score(-1.0, table, up_is_bearish=False) == -1


def test_rescale_maps_onto_plus_minus_100_and_clamps() -> None:
    assert rescale(1.0, 2.0) == 50.0
    assert rescale(-2.0, 2.0) == -100.0
    assert rescale(5.0, 2.0) == 100.0
    assert rescale(1.0, 0.0) == 0.0


def test_zscore_needs_enough_history_and_spread() -> None:
    assert zscore(3.0, [1.0, 2.0], min_samples=5) is None
    assert zscore(3.0, [1.0] * 10, min_samples=5) is None
    history = [0.0, 1.0, 2.0, 3.0, 4.0]
    expected = (6.0 - 2.0) / stdev(history)
    assert zscore(6.0, history, min_samples=5) == pytest.approx(expected)


def test_sma_trend_needs_price_and_slope_to_agree() -> None:
    rising = [float(n) for n in range(30)]
    assert sma_trend(rising, period=20, slope_lookback=5) == 1
    falling = list(reversed(rising))
    assert sma_trend(falling, period=20, slope_lookback=5) == -1
    # Rising SMA but the last print has dropped below it: no trend call.
    dipped = [*rising[:-1], 0.0]
    assert sma_trend(dipped, period=20, slope_lookback=5) == 0
    assert sma_trend([1.0, 2.0], period=20, slope_lookback=5) == 0
