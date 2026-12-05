"""Hand-made ``ChainFacts`` for the Gamma and Volatility engine tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from chartnexus.contexts.sitt.domain.chain import ChainFacts

TUESDAY = date(2026, 12, 8)


def facts(**overrides: Any) -> ChainFacts:
    """NIFTY at 25,000 between a 24,700 put wall and a 25,300 call wall,
    above a 24,800 flip, max pain at spot, PCR 1.0, no OI build-up."""
    base = ChainFacts(
        underlying="NIFTY",
        expiry=TUESDAY,
        captured_at=datetime(2026, 12, 4, 10, 30, tzinfo=UTC),
        spot=25000.0,
        source="live",
        step=50.0,
        atm=25000.0,
        years=4 / 365,
        net_gex=100.0,
        abs_gex=900.0,
        iv_coverage=1.0,
        flip=24800.0,
        call_wall=25300.0,
        put_wall=24700.0,
        max_call_oi_strike=25300.0,
        max_put_oi_strike=24700.0,
        call_wall_oi_change=500,
        put_wall_oi_change=900,
        max_pain=25000.0,
        pcr=1.0,
        pcr_near=1.0,
        call_oi_change_near=0,
        put_oi_change_near=0,
        oi_change_basis="previous session",
        straddle=300.0,
        atm_iv=12.0,
        put25_iv=13.0,
        call25_iv=11.5,
        profile=(),
        forward=25040.0,
    )
    return replace(base, **overrides)
