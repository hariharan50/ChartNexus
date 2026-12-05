"""Implied volatility on the parity-implied forward (Black-76).

Index options price off the forward, not spot. Solving against spot with a
flat 7% rate (what the shared backfill does) leaves call IVs several points
above put IVs at the same strike whenever the market forward differs from
``spot x e^(rT)``. That reads as a skew that isn't there. The forward is
taken from put-call parity at the strike where call and put are closest:
``F = K + (C - P) x e^(rT)``. With it, a strike's call and put agree.

Prices are last trades. Outside the session they are the close's, so time
is measured from the 15:30 close the prices belong to, not from the capture.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from chartnexus.contexts.sitt.domain.chain import ChainLeg

_IST = ZoneInfo("Asia/Kolkata")
_OPEN = time(9, 15)
_CLOSE = time(15, 30)
_SATURDAY = 5
_LOW, _HIGH = 0.005, 3.0
_ITERATIONS = 80


def pricing_time(captured_at: datetime) -> datetime:
    """When the captured prices were last traded (session hours only)."""
    local = captured_at.astimezone(_IST)
    day = local.date()
    if local.weekday() < _SATURDAY and _OPEN <= local.time() <= _CLOSE:
        return local
    if local.weekday() >= _SATURDAY or local.time() < _OPEN:
        day -= timedelta(days=1)
        while day.weekday() >= _SATURDAY:
            day -= timedelta(days=1)
    return datetime.combine(day, _CLOSE, tzinfo=_IST)


def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def black76(
    *, forward: float, strike: float, years: float, rate: float, vol: float, call: bool
) -> float:
    root = vol * math.sqrt(years)
    d1 = (math.log(forward / strike) + 0.5 * vol * vol * years) / root
    d2 = d1 - root
    discount = math.exp(-rate * years)
    if call:
        return discount * (forward * _ncdf(d1) - strike * _ncdf(d2))
    return discount * (strike * _ncdf(-d2) - forward * _ncdf(-d1))


def solve(
    price: float, *, forward: float, strike: float, years: float, rate: float, call: bool
) -> float | None:
    """Annual volatility (0.142 = 14.2%) by bisection, or ``None``.

    ``None`` for a price at or under intrinsic, or one no volatility in
    0.5%..300% reproduces: a stale print, not a level to model.
    """
    discount = math.exp(-rate * years)
    intrinsic = discount * max(0.0, (forward - strike) if call else (strike - forward))
    if price <= intrinsic or years <= 0 or forward <= 0:
        return None
    low, high = _LOW, _HIGH

    def model(vol: float) -> float:
        return black76(forward=forward, strike=strike, years=years, rate=rate, vol=vol, call=call)

    if not model(low) <= price <= model(high):
        return None
    for _ in range(_ITERATIONS):
        mid = 0.5 * (low + high)
        if model(mid) < price:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)


def implied_forward(legs: Iterable[ChainLeg], *, years: float, rate: float) -> float | None:
    """``K + (C - P) e^(rT)`` at the strike where call and put trade closest."""
    calls: dict[float, float] = {}
    puts: dict[float, float] = {}
    for leg in legs:
        if leg.ltp and leg.ltp > 0:
            (calls if leg.side == "CE" else puts)[leg.strike] = leg.ltp
    both = [strike for strike in calls if strike in puts]
    if not both:
        return None
    strike = min(both, key=lambda k: abs(calls[k] - puts[k]))
    return strike + (calls[strike] - puts[strike]) * math.exp(rate * years)
