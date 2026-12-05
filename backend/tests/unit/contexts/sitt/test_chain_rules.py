"""Chain rules: the monthly contract, whose OI a capture shows, freshness,
and the chain side of the Volatility Lab."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.domain.chain import monthly_expiry
from chartnexus.contexts.sitt.domain.clock import at_ist, chain_fresh, oi_session
from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.volatility import (
    ChainVol,
    VixInput,
    compute_volatility,
    trading_days_to,
)
from tests.unit.contexts.sitt.chain_fixtures import facts

pytestmark = pytest.mark.unit

FRIDAY = date(2026, 12, 4)
MONDAY = date(2026, 12, 7)
DECEMBER = [date(2026, 12, d) for d in (8, 15, 22, 29)]
JANUARY = [date(2027, 1, d) for d in (5, 12, 19, 26)]
LIVE = timedelta(minutes=30)
GRACE = timedelta(minutes=10)


@pytest.mark.parametrize(
    ("near", "expected"),
    [
        (date(2026, 12, 8), date(2026, 12, 29)),  # weekly → the month's last
        (date(2026, 12, 29), date(2027, 1, 26)),  # monthly week → next month's
        (date(2027, 1, 26), None),  # nothing listed after it
    ],
)
def test_monthly_expiry(near: date, expected: date | None) -> None:
    assert monthly_expiry(DECEMBER + JANUARY, near) == expected


@pytest.mark.parametrize(
    ("moment", "session"),
    [
        (at_ist(FRIDAY, time(20, 17)), FRIDAY),  # after the close: Friday's OI
        (at_ist(MONDAY, time(8, 45)), FRIDAY),  # before the open: still Friday's
        (at_ist(MONDAY, time(9, 15)), MONDAY),
        (at_ist(date(2026, 12, 6), time(12, 0)), FRIDAY),  # Sunday
    ],
)
def test_oi_session(moment: datetime, session: date) -> None:
    assert oi_session(moment, frozenset()) == session


def test_a_chain_is_fresh_in_session_only_while_recent() -> None:
    now = at_ist(MONDAY, time(11, 0))
    assert chain_fresh(now - timedelta(minutes=20), now, (), live_max_age=LIVE, close_grace=GRACE)
    assert not chain_fresh(
        now - timedelta(minutes=40), now, (), live_max_age=LIVE, close_grace=GRACE
    )


def test_out_of_session_a_chain_must_carry_the_last_close() -> None:
    sunday = at_ist(date(2026, 12, 6), time(18, 0))
    after_close = at_ist(FRIDAY, time(15, 25))  # within the grace
    midday = at_ist(FRIDAY, time(12, 0))
    assert chain_fresh(after_close, sunday, (), live_max_age=LIVE, close_grace=GRACE)
    assert not chain_fresh(midday, sunday, (), live_max_age=LIVE, close_grace=GRACE)


def test_trading_days_to_expiry_counts_weekdays_inclusive() -> None:
    assert trading_days_to(MONDAY, date(2026, 12, 8)) == 2
    assert trading_days_to(date(2026, 12, 4), date(2026, 12, 8)) == 3  # Fri, Mon, Tue
    assert trading_days_to(MONDAY, MONDAY) == 1
    assert trading_days_to(MONDAY, FRIDAY) == 1  # expired: never zero


def _flat(close: float) -> DailySeries:
    bars = tuple(
        DailyBar(FRIDAY - timedelta(days=i), close, close, close, close) for i in range(9, -1, -1)
    )
    return DailySeries(key="NIFTY", bars=bars, source="test")


def _vol(chain: ChainVol, vix: VixInput | None = None):  # type: ignore[no-untyped-def]
    return compute_volatility(
        underlying="NIFTY",
        index=_flat(25000.0),
        vix=vix,
        vix_daily=None,
        trade_date=MONDAY,
        run_slot="t",
        config=DEFAULT_CONFIG.volatility,
        chain=chain,
    )


def test_straddle_bands_skew_change_and_term() -> None:
    result = _vol(
        ChainVol(
            near=facts(),  # straddle 300, expiry Tue: 2 trading days from Monday
            previous=facts(put25_iv=12.0, call25_iv=11.5),
            monthly=facts(expiry=date(2026, 12, 29), atm_iv=13.0),
        )
    )
    move = 300 / math.sqrt(2)
    prices = {level.name: level.price for level in result.levels}
    assert prices["Straddle +1d"] == pytest.approx(25000 + move)
    assert prices["Straddle -1d"] == pytest.approx(25000 - move)
    assert result.payload["skew"] == {"now": 1.5, "previous": 0.5, "change": 1.0}
    assert result.payload["term"]["shape"] == "CONTANGO"  # 13.0 - 12.0 > 0.5
    assert result.payload["implied"]["basis"].startswith("ATM IV")
    assert result.label.startswith(f"±{move / 25000 * 100:.2f}%")  # no VIX: straddle move
    assert not result.stale and result.confidence == 1.0


def test_the_same_expiry_twice_is_no_term_structure() -> None:
    result = _vol(ChainVol(near=facts(), monthly=facts()))
    assert "term" not in result.payload


def test_neither_vix_nor_chain_is_stale() -> None:
    old = VixInput(16.0, datetime(2026, 11, 20, 10, tzinfo=UTC), "close")
    assert _vol(ChainVol(), vix=old).stale
