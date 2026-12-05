"""The behaviour reads on the Gamma Exposure page: regime, pin, curve, events.

GEX says what kind of day to expect, not which way. These tests pin the
reads that turn the profile into that sentence.
"""

from __future__ import annotations

import pytest

from chartnexus.contexts.options_analytics.domain.gex_math import (
    StrikeGex,
    gamma_concentration,
    net_gex_curve,
    pin_strike,
    zero_gamma,
)
from chartnexus.contexts.options_analytics.domain.gex_regime import (
    FlipPoint,
    Regime,
    flip_crossings,
    read_regime,
)
from tests.unit.contexts.options_analytics.test_gex import (
    SPOT,
    TENANT,
    _ladder,
    _service,
    _snap,
)

pytestmark = pytest.mark.unit

AXIS = [SPOT + 50.0 * offset for offset in range(-5, 6)]
STACKED = _ladder(
    call_oi={SPOT + 100.0: 90_000, SPOT + 150.0: 90_000},
    put_oi={SPOT - 100.0: 90_000, SPOT - 150.0: 90_000},
)


# -- regime -----------------------------------------------------------------


def test_above_the_flip_with_a_positive_book_is_positive() -> None:
    read = read_regime(spot=24_700.0, flip=24_650.0, net_total=5.0)
    assert (read.regime, read.basis) == (Regime.POSITIVE, "flip")


def test_below_the_flip_with_a_negative_book_is_negative() -> None:
    assert read_regime(spot=24_600.0, flip=24_650.0, net_total=-5.0).regime is Regime.NEGATIVE


def test_the_flip_and_the_total_disagreeing_is_mixed() -> None:
    assert read_regime(spot=24_700.0, flip=24_650.0, net_total=-5.0).regime is Regime.MIXED


def test_sitting_on_the_flip_is_in_transition() -> None:
    # 20 points on 24,650 is inside the 0.1% band.
    assert read_regime(spot=24_630.0, flip=24_650.0, net_total=-5.0).regime is Regime.MIXED


def test_without_a_flip_the_total_sign_stands_in() -> None:
    read = read_regime(spot=24_700.0, flip=None, net_total=-2.0)
    assert (read.regime, read.basis) == (Regime.NEGATIVE, "total")
    assert read_regime(spot=1.0, flip=None, net_total=0.0).regime is Regime.UNKNOWN


def test_flip_crossings_are_reported_once_each_way() -> None:
    points = [
        FlipPoint("09:30", 24_700.0, 24_650.0),
        FlipPoint("09:45", 24_690.0, 24_650.0),
        FlipPoint("10:00", 24_560.0, 24_650.0),  # settled below
        FlipPoint("10:15", 24_610.0, None),  # no flip: says nothing
        FlipPoint("10:30", 24_640.0, 24_650.0),  # inside the band: no side
        FlipPoint("10:45", 24_720.0, 24_650.0),  # settled above
    ]
    events = flip_crossings(points)
    assert [(e.t, e.before, e.after) for e in events] == [
        ("10:00", "above", "below"),
        ("10:45", "below", "above"),
    ]


def test_wobbling_on_the_flip_is_not_a_regime_change() -> None:
    """Spot a few points either side of the flip is one regime, not ten."""
    points = [FlipPoint(str(i), 24_650.0 + (5.0 if i % 2 else -5.0), 24_650.0) for i in range(10)]
    assert flip_crossings(points) == []


# -- pin, curve, concentration ------------------------------------------------


def test_the_pin_is_the_busiest_strike_on_either_side() -> None:
    entries = [
        StrikeGex(strike=24_600.0, call_gex=1.0, put_gex=-6.0),
        StrikeGex(strike=24_650.0, call_gex=4.0, put_gex=-4.0),  # nets 0, busiest
        StrikeGex(strike=24_700.0, call_gex=7.0, put_gex=0.0),
    ]
    assert pin_strike(entries) == 24_650.0
    assert pin_strike([StrikeGex(strike=1.0, call_gex=0.0, put_gex=0.0)]) is None


def test_the_curve_crosses_zero_at_the_flip() -> None:
    years = 0.02
    flip = zero_gamma(STACKED, spot=SPOT, years=years, axis=AXIS)
    assert flip is not None
    levels = [flip - 5.0, flip + 5.0]
    (_, below), (_, above) = net_gex_curve(STACKED, levels=levels, years=years)
    assert below < 0.0 < above


def test_concentration_is_the_share_near_spot() -> None:
    entries = [
        StrikeGex(strike=24_650.0, call_gex=3.0, put_gex=-3.0),
        StrikeGex(strike=24_700.0, call_gex=2.0, put_gex=0.0),
        StrikeGex(strike=25_000.0, call_gex=2.0, put_gex=0.0),
    ]
    share = gamma_concentration(entries, spot=24_650.0, step=50.0, reach=2)
    assert share == pytest.approx(8.0 / 10.0)
    assert gamma_concentration([], spot=1.0, step=50.0) == 0.0


# -- payload ----------------------------------------------------------------


async def test_frames_carry_the_behaviour_reads() -> None:
    payload = await _service([_snap(0, STACKED), _snap(15, STACKED)])(TENANT, "NIFTY")
    frame = payload["frames"][-1]
    assert frame["regime"] in {"positive", "negative", "mixed", "unknown"}
    assert frame["pin_strike"] in payload["strikes"]
    assert frame["pcr"] == pytest.approx(1.0)
    assert frame["minutes_to_expiry"] > 0
    assert 0.0 <= frame["atm_concentration"] <= 1.0
    assert len(frame["curve"]) == 25
    assert payload["is_expiry_day"] is False
    assert payload["events"] == []


async def test_an_empty_day_still_carries_the_new_keys() -> None:
    payload = await _service([])(TENANT, "NIFTY")
    assert payload["events"] == []
    assert payload["is_expiry_day"] is False
