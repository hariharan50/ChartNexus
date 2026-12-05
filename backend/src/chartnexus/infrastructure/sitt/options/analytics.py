"""Implements ``sitt.ChainAnalytics`` with the maths ``options_analytics`` already owns.

IVs are re-solved here on the parity-implied forward (``implied.py``) rather
than taken from the shared spot-based backfill, which skews calls against puts.

Contexts never import each other, so this bridge is where SITT borrows the GEX
profile, the gamma flip, the walls, max pain, PCR and Black-Scholes greeks,
and hands back plain ``ChainFacts``. Pure: no I/O.

Units follow ``gex_math``: open interest is in underlying units (no extra lot
multiplier) and exposure is rupees per 1% move, shown here in crore.
"""

from __future__ import annotations

import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

from chartnexus.contexts.options_analytics.domain.gex_math import (
    DEFAULT_RISK_FREE_RATE,
    call_wall,
    put_wall,
    strike_profile,
    zero_gamma,
)
from chartnexus.contexts.options_analytics.domain.greeks_math import greeks, unit_vol
from chartnexus.contexts.options_analytics.domain.oi_math import (
    ChainRow,
    atm_strike,
    infer_step,
    max_pain,
    pcr_oi,
    rows_within,
)
from chartnexus.contexts.sitt.domain.chain import ChainFacts, ChainLeg, ChainSnap, StrikeExposure
from chartnexus.contexts.sitt.domain.config import GammaConfig
from chartnexus.infrastructure.sitt.options.implied import implied_forward, pricing_time, solve

_IST = ZoneInfo("Asia/Kolkata")
_EXPIRY_CLOSE = time(15, 30)
_YEAR_SECONDS = 365.0 * 24 * 3600
#: Never price with less than an hour to go: gamma explodes at zero time.
_MIN_YEARS = 3600.0 / _YEAR_SECONDS
_CRORE = 1e7
_TARGET_DELTA = 0.25
_RATE = DEFAULT_RISK_FREE_RATE


class OptionsChainAnalytics:
    def analyse(
        self, snap: ChainSnap, config: GammaConfig, *, baseline: ChainSnap | None = None
    ) -> ChainFacts:
        changes, basis = oi_changes(snap, baseline)
        expiry_close = datetime.combine(snap.expiry, _EXPIRY_CLOSE, tzinfo=_IST)
        years = max(
            (expiry_close - pricing_time(snap.captured_at)).total_seconds() / _YEAR_SECONDS,
            _MIN_YEARS,
        )
        forward = implied_forward(snap.legs, years=years, rate=_RATE)
        ivs = leg_ivs(snap.legs, forward=forward, years=years)
        rows = [
            ChainRow(
                strike=leg.strike,
                option_type=leg.side,
                oi=leg.oi,
                oi_change=changes.get((leg.strike, leg.side), 0) if changes is not None else 0,
                ltp=leg.ltp or 0.0,
                volume=leg.volume,
                iv=ivs.get((leg.strike, leg.side)),
            )
            for leg in snap.legs
        ]
        strikes = sorted({row.strike for row in rows})
        step = infer_step(strikes)
        spot = snap.spot
        atm = atm_strike(spot, strikes, step)
        # Greeks on the forward: Black-Scholes with spot = F e^(-rT) is Black-76.
        delta_spot = forward * math.exp(-_RATE * years) if forward else spot

        reach = config.profile_strikes * step
        axis = [k for k in strikes if atm - reach - 1e-6 <= k <= atm + reach + 1e-6]
        profile = strike_profile(rows, spot=spot, years=years, axis=axis)
        band = spot * config.flip_range_pct / 100
        flip_axis = [k for k in strikes if spot - band <= k <= spot + band]
        flip = zero_gamma(rows, spot=spot, years=years, axis=flip_axis)

        calls = {row.strike: row for row in rows if row.is_call}
        puts = {row.strike: row for row in rows if row.is_put}
        top_call = call_wall(profile.strikes)
        top_put = put_wall(profile.strikes)

        near_reach = config.near_strikes * step
        near = rows_within(rows, atm - near_reach, atm + near_reach)
        pcr_all = pcr_oi(rows) or None
        pcr_near = pcr_oi(near) or None
        pain = max_pain(rows, strikes) or None

        atm_call, atm_put = calls.get(atm), puts.get(atm)
        straddle = (
            atm_call.ltp + atm_put.ltp
            if atm_call is not None and atm_put is not None and atm_call.ltp and atm_put.ltp
            else None
        )
        atm_ivs = [leg.iv for leg in (atm_call, atm_put) if leg is not None and leg.iv]

        return ChainFacts(
            underlying=snap.underlying,
            expiry=snap.expiry,
            captured_at=snap.captured_at,
            spot=spot,
            source=snap.source,
            step=step,
            atm=atm,
            years=years,
            net_gex=profile.net_total / _CRORE,
            abs_gex=profile.abs_total / _CRORE,
            iv_coverage=profile.iv_coverage,
            flip=flip,
            call_wall=top_call,
            put_wall=top_put,
            max_call_oi_strike=_max_oi(calls),
            max_put_oi_strike=_max_oi(puts),
            call_wall_oi_change=_change_at(changes, top_call, "CE"),
            put_wall_oi_change=_change_at(changes, top_put, "PE"),
            max_pain=pain,
            pcr=pcr_all,
            pcr_near=pcr_near,
            call_oi_change_near=(
                sum(row.oi_change for row in near if row.is_call) if changes is not None else None
            ),
            put_oi_change_near=(
                sum(row.oi_change for row in near if row.is_put) if changes is not None else None
            ),
            oi_change_basis=basis,
            straddle=straddle,
            atm_iv=sum(atm_ivs) / len(atm_ivs) if atm_ivs else None,
            put25_iv=_iv_at_delta(puts.values(), delta_spot, years, -_TARGET_DELTA),
            call25_iv=_iv_at_delta(calls.values(), delta_spot, years, _TARGET_DELTA),
            forward=forward,
            profile=tuple(
                StrikeExposure(
                    strike=entry.strike,
                    call_gex=entry.call_gex / _CRORE,
                    put_gex=entry.put_gex / _CRORE,
                    call_oi=calls[entry.strike].oi if entry.strike in calls else 0,
                    put_oi=puts[entry.strike].oi if entry.strike in puts else 0,
                )
                for entry in profile.strikes
            ),
        )


def leg_ivs(
    legs: tuple[ChainLeg, ...], *, forward: float | None, years: float
) -> dict[tuple[float, str], float]:
    """Each leg's IV (percent) on the forward.

    A leg whose price can't be solved (a stale in-the-money print) borrows its
    strike's other leg: on the forward the two agree. With no forward at all,
    the stored IV is used as captured.
    """
    if forward is None:
        return {(leg.strike, leg.side): leg.iv for leg in legs if leg.iv}
    solved: dict[tuple[float, str], float] = {}
    for leg in legs:
        if not leg.ltp:
            continue
        vol = solve(
            leg.ltp,
            forward=forward,
            strike=leg.strike,
            years=years,
            rate=_RATE,
            call=leg.side == "CE",
        )
        if vol is not None:
            solved[(leg.strike, leg.side)] = vol * 100
    for leg in legs:
        key = (leg.strike, leg.side)
        if key not in solved:
            other = solved.get((leg.strike, "PE" if leg.side == "CE" else "CE"))
            if other is not None:
                solved[key] = other
    return solved


def oi_changes(
    snap: ChainSnap, baseline: ChainSnap | None
) -> tuple[dict[tuple[float, str], int] | None, str]:
    """Per-leg OI change and where it came from.

    Against SITT's own previous-session chain of the same expiry when there is
    one (a leg missing from it counts from zero: a newly listed strike). Else
    the broker's figure, unless every leg reads 0: Kite reports 0 when it has
    no previous-session baseline, and a false "no change" would score.
    """
    if baseline is not None and baseline.expiry == snap.expiry:
        before = {(leg.strike, leg.side): leg.oi for leg in baseline.legs}
        return (
            {
                (leg.strike, leg.side): leg.oi - before.get((leg.strike, leg.side), 0)
                for leg in snap.legs
            },
            "previous session",
        )
    if any(leg.oi_change for leg in snap.legs):
        return {(leg.strike, leg.side): leg.oi_change for leg in snap.legs}, "broker"
    return None, "unavailable"


def _change_at(
    changes: dict[tuple[float, str], int] | None, strike: float | None, side: str
) -> int | None:
    if changes is None or strike is None:
        return None
    return changes.get((strike, side))


def _max_oi(legs: dict[float, ChainRow]) -> float | None:
    live = [row for row in legs.values() if row.oi > 0]
    return max(live, key=lambda row: row.oi).strike if live else None


def _iv_at_delta(legs: object, spot: float, years: float, target: float) -> float | None:
    """The IV of the out-of-the-money leg whose delta is nearest ``target``."""
    best: tuple[float, float] | None = None
    for row in legs:  # type: ignore[attr-defined]
        if row.iv is None or row.iv <= 0:
            continue
        otm = row.strike < spot if target < 0 else row.strike > spot
        if not otm:
            continue
        delta = greeks(
            option_type=row.option_type,
            spot=spot,
            strike=row.strike,
            years=years,
            vol=unit_vol(row.iv),
        ).delta
        gap = abs(delta - target)
        if best is None or gap < best[0]:
            best = (gap, row.iv)
    return best[1] if best else None
