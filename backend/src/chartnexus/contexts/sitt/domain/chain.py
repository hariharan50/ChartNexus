"""Option chains as SITT holds them, and the facts read off one.

``ChainSnap`` is what was captured from the broker. ``ChainFacts`` is what the
options maths (reused from ``options_analytics`` through the bridge) reads off
it: exposure, walls, flip, max pain, PCR, straddle, 25-delta IVs. The engines
only ever see facts, so they stay pure and testable with hand-made numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class ChainLeg:
    strike: float
    side: str  # "CE" | "PE"
    oi: int
    #: The broker's day change in open interest.
    oi_change: int
    ltp: float | None
    #: Percent (14.2 means 14.2%). ``None`` when not quoted, never 0.
    iv: float | None
    volume: int


@dataclass(frozen=True, slots=True)
class ChainSnap:
    underlying: str
    expiry: date
    captured_at: datetime
    spot: float
    future: float | None
    lot_size: int | None
    #: "live" only: simulated chains are never stored.
    source: str
    #: "near" (the expiry traded next) or "monthly" (for the term structure).
    role: str
    legs: tuple[ChainLeg, ...]


@dataclass(frozen=True, slots=True)
class StrikeExposure:
    strike: float
    #: Crore of rupee gamma per 1% move; calls positive, puts negative.
    call_gex: float
    put_gex: float
    call_oi: int
    put_oi: int


@dataclass(frozen=True, slots=True)
class ChainFacts:
    underlying: str
    expiry: date
    captured_at: datetime
    spot: float
    source: str
    step: float
    atm: float
    #: Calendar years to the expiry's 15:30 IST close, as priced.
    years: float
    #: Net / gross exposure in crore per 1% move.
    net_gex: float
    abs_gex: float
    #: Share of open interest whose leg carried an IV (0..1).
    iv_coverage: float
    flip: float | None
    call_wall: float | None
    put_wall: float | None
    #: Highest open interest per side (the OI reading of resistance/support).
    max_call_oi_strike: float | None
    max_put_oi_strike: float | None
    #: ``None`` when no baseline exists (Kite publishes no previous OI).
    call_wall_oi_change: int | None
    put_wall_oi_change: int | None
    max_pain: float | None
    pcr: float | None
    #: PCR over ±``near_strikes`` around ATM.
    pcr_near: float | None
    call_oi_change_near: int | None
    put_oi_change_near: int | None
    #: Where the OI change came from: "previous session" (SITT's own stored
    #: chain), "broker", or "unavailable".
    oi_change_basis: str
    #: ATM call + put premium.
    straddle: float | None
    atm_iv: float | None
    put25_iv: float | None
    call25_iv: float | None
    profile: tuple[StrikeExposure, ...]
    #: Parity-implied forward the IVs were solved on.
    forward: float | None = None


def monthly_expiry(expiries: list[date] | tuple[date, ...], near: date) -> date | None:
    """The monthly contract for the term structure.

    The last listed expiry in the near expiry's month; when that *is* the near
    one (monthly week), the last one in the following month.
    """
    same = [e for e in expiries if (e.year, e.month) == (near.year, near.month)]
    pick = max(same) if same else None
    if pick is not None and pick != near:
        return pick
    later = sorted(e for e in expiries if e > near)
    if not later:
        return None
    first = later[0]
    month = [e for e in later if (e.year, e.month) == (first.year, first.month)]
    return max(month)
