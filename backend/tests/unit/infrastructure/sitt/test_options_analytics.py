"""SITT's options bridge: forward-based IVs and the facts read off a chain.

The chain is priced with Black-76 at a flat 15% volatility on a forward of
25,050 (spot 25,000), so every IV must come back as 15% for both legs, with
no skew. A spot-based solver would put calls above puts here.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, datetime

import pytest

from chartnexus.contexts.sitt.domain.chain import ChainLeg, ChainSnap
from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG, IST
from chartnexus.infrastructure.sitt.options.analytics import OptionsChainAnalytics, oi_changes
from chartnexus.infrastructure.sitt.options.implied import (
    black76,
    implied_forward,
    pricing_time,
    solve,
)

pytestmark = pytest.mark.unit

RATE = 0.07
FORWARD = 25050.0
EXPIRY = date(2026, 12, 8)
CAPTURED = datetime(2026, 12, 4, 11, 0, tzinfo=IST)  # in session
YEARS = (datetime(2026, 12, 8, 15, 30, tzinfo=IST) - CAPTURED).total_seconds() / (365 * 86400)


def leg(strike: float, side: str, oi: int, change: int = 0) -> ChainLeg:
    price = black76(
        forward=FORWARD, strike=strike, years=YEARS, rate=RATE, vol=0.15, call=side == "CE"
    )
    return ChainLeg(strike, side, oi, change, round(price, 2), None, 1000)


def chain(changes: bool = False) -> ChainSnap:
    legs: list[ChainLeg] = []
    for strike in range(24500, 25601, 50):
        call_oi = 900_000 if strike == 25300 else 100_000
        put_oi = 1_200_000 if strike == 24700 else 100_000
        legs.append(leg(strike, "CE", call_oi, 5_000 if changes else 0))
        legs.append(leg(strike, "PE", put_oi, 7_000 if changes else 0))
    return ChainSnap("NIFTY", EXPIRY, CAPTURED, 25000.0, None, 75, "live", "near", tuple(legs))


def test_black76_round_trips_through_the_solver() -> None:
    for strike, call in ((24800.0, False), (25050.0, True), (25400.0, True)):
        price = black76(forward=FORWARD, strike=strike, years=YEARS, rate=RATE, vol=0.18, call=call)
        vol = solve(price, forward=FORWARD, strike=strike, years=YEARS, rate=RATE, call=call)
        assert vol == pytest.approx(0.18, abs=1e-6)


def test_a_price_under_intrinsic_has_no_iv() -> None:
    assert solve(10.0, forward=FORWARD, strike=24000.0, years=YEARS, rate=RATE, call=True) is None


def test_the_forward_comes_from_put_call_parity() -> None:
    assert implied_forward(chain().legs, years=YEARS, rate=RATE) == pytest.approx(FORWARD, abs=0.5)


@pytest.mark.parametrize(
    ("captured", "priced"),
    [
        (datetime(2026, 12, 4, 20, 17, tzinfo=IST), datetime(2026, 12, 4, 15, 30, tzinfo=IST)),
        (datetime(2026, 12, 7, 8, 45, tzinfo=IST), datetime(2026, 12, 4, 15, 30, tzinfo=IST)),
        (datetime(2026, 12, 6, 12, 0, tzinfo=IST), datetime(2026, 12, 4, 15, 30, tzinfo=IST)),
        (CAPTURED, CAPTURED),
    ],
)
def test_prices_are_valued_when_they_last_traded(captured: datetime, priced: datetime) -> None:
    assert pricing_time(captured) == priced


def test_facts_read_off_a_flat_vol_chain() -> None:
    result = OptionsChainAnalytics().analyse(chain(), DEFAULT_CONFIG.gamma)
    assert result.forward == pytest.approx(FORWARD, abs=0.5)
    assert result.atm == 25000.0 and result.step == 50.0
    assert result.atm_iv == pytest.approx(15.0, abs=0.05)
    assert result.put25_iv == pytest.approx(15.0, abs=0.05)
    assert result.call25_iv == pytest.approx(15.0, abs=0.05)
    assert result.call_wall == 25300.0 and result.put_wall == 24700.0
    assert result.max_call_oi_strike == 25300.0 and result.max_put_oi_strike == 24700.0
    assert result.iv_coverage == pytest.approx(1.0)
    assert result.flip is not None and 24700.0 < result.flip < 25300.0
    atm_call = next(x for x in chain().legs if x.strike == 25000 and x.side == "CE")
    atm_put = next(x for x in chain().legs if x.strike == 25000 and x.side == "PE")
    assert result.straddle == pytest.approx((atm_call.ltp or 0) + (atm_put.ltp or 0))
    # Kite's all-zero change means "no baseline", never "no change".
    assert result.oi_change_basis == "unavailable"
    assert result.call_oi_change_near is None and result.call_wall_oi_change is None


def test_oi_change_against_the_previous_session_chain() -> None:
    today = chain()
    before = replace(
        today,
        captured_at=datetime(2026, 12, 3, 20, 0, tzinfo=IST),
        legs=tuple(replace(x, oi=x.oi - 1_000) for x in today.legs if x.strike != 25600),
    )
    changes, basis = oi_changes(today, before)
    assert basis == "previous session"
    assert changes is not None
    assert changes[(25000.0, "CE")] == 1_000
    assert changes[(25600.0, "PE")] == 100_000  # newly listed: counted from zero
    result = OptionsChainAnalytics().analyse(today, DEFAULT_CONFIG.gamma, baseline=before)
    # ATM ± 5 strikes = 11 strikes x 1,000 per side.
    assert result.call_oi_change_near == 11_000 and result.put_oi_change_near == 11_000
    assert result.put_wall_oi_change == 1_000


def test_a_baseline_of_another_expiry_is_ignored_and_broker_changes_used() -> None:
    today = chain(changes=True)
    other = replace(today, expiry=date(2026, 12, 15))
    changes, basis = oi_changes(today, other)
    assert basis == "broker"
    assert changes is not None and changes[(25000.0, "PE")] == 7_000


def test_years_never_reach_zero_at_expiry() -> None:
    late = replace(chain(), captured_at=datetime(2026, 12, 8, 15, 29, tzinfo=IST))
    result = OptionsChainAnalytics().analyse(late, DEFAULT_CONFIG.gamma)
    assert result.years >= 3600 / (365 * 86400) - 1e-12
    assert math.isfinite(result.net_gex)
