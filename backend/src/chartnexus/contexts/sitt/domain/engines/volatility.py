"""Module D: Volatility Lab (SPEC §5.D).

* Expected move from India VIX: ``ref x VIX / 100 / sqrt(252)`` → 1SD and 2SD
  bands for the Level Ladder.
* Straddle-implied move: ATM call + put of the near expiry, scaled to one day
  by ``sqrt(trading days to expiry)`` → ±1-day bands. (A straddle prices about
  0.8 of a one-SD move; the bands are the straddle itself, as the spec says.)
* Realised volatility (5 sessions, annualised) against implied → CHEAP / FAIR /
  RICH. Implied is the chain's ATM IV when a fresh live chain exists, else VIX.
* 25-delta skew (put IV - call IV) and its change since the last session's chain.
* Term structure: monthly ATM IV - weekly ATM IV → CONTANGO / FLAT / BACKWARDATION.
* India VIX percentile over a year.

Volatility is not directional: the module has no score and never feeds the
Master Bias, only levels and context.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from chartnexus.contexts.sitt.domain.chain import ChainFacts
from chartnexus.contexts.sitt.domain.config import VolatilityConfig
from chartnexus.contexts.sitt.domain.daily import DailySeries
from chartnexus.contexts.sitt.domain.result import Level, LevelKind, ModuleResult
from chartnexus.contexts.sitt.domain.scoring import percentile_rank, stdev

MODULE = "volatility"
_SATURDAY = 5


@dataclass(frozen=True, slots=True)
class VixInput:
    value: float
    at: datetime
    #: "live" (a fresh intraday reading) or "close" (the last daily close).
    basis: str


@dataclass(frozen=True, slots=True)
class ChainVol:
    """The option-chain side of the lab. Every field optional: fail soft."""

    near: ChainFacts | None = None
    #: The last session's near chain, for the skew change.
    previous: ChainFacts | None = None
    monthly: ChainFacts | None = None


def trading_days_to(session: date, expiry: date) -> int:
    """Weekdays from ``session`` to ``expiry`` inclusive, at least 1."""
    if expiry < session:
        return 1
    days = 0
    probe = session
    while probe <= expiry:
        if probe.weekday() < _SATURDAY:
            days += 1
        probe += timedelta(days=1)
    return max(1, days)


def skew(facts: ChainFacts | None) -> float | None:
    if facts is None or facts.put25_iv is None or facts.call25_iv is None:
        return None
    return facts.put25_iv - facts.call25_iv


def compute_volatility(
    *,
    underlying: str,
    index: DailySeries | None,
    vix: VixInput | None,
    vix_daily: DailySeries | None,
    trade_date: date,
    run_slot: str,
    config: VolatilityConfig,
    chain: ChainVol | None = None,
) -> ModuleResult:
    chain = chain or ChainVol()
    completed = index.before(trade_date) if index else ()
    vix_ok = vix is not None and trade_date - vix.at.date() <= timedelta(days=config.max_age_days)
    if not completed or (not vix_ok and chain.near is None):
        missing = "index history" if not completed else "a recent India VIX print or option chain"
        return ModuleResult(
            module=MODULE,
            trade_date=trade_date,
            run_slot=run_slot,
            underlying=underlying,
            score=None,
            label="STALE",
            confidence=0.0,
            stale=True,
            data_ts=None,
            payload={"missing": missing},
        )

    reference = completed[-1].close
    items: list[dict[str, Any]] = []
    levels: list[Level] = []
    payload: dict[str, Any] = {
        "reference": {
            "price": reference,
            "basis": "previous close",
            "day": completed[-1].day.isoformat(),
        },
    }

    one_sigma: float | None = None
    daily_pct: float | None = None
    if vix_ok and vix is not None:
        daily_pct = vix.value / math.sqrt(config.trading_days)
        one_sigma = reference * daily_pct / 100.0
        levels += [
            Level(reference + 2 * one_sigma, "VIX +2SD", LevelKind.BAND, MODULE),
            Level(reference + one_sigma, "VIX +1SD", LevelKind.BAND, MODULE),
            Level(reference - one_sigma, "VIX -1SD", LevelKind.BAND, MODULE),
            Level(reference - 2 * one_sigma, "VIX -2SD", LevelKind.BAND, MODULE),
        ]
        items += [
            {"name": "India VIX", "value": round(vix.value, 2), "note": vix.basis},
            {
                "name": "VIX move (1SD)",
                "value": round(one_sigma, 1),
                "pct": round(daily_pct, 3),
            },
        ]
        payload["vix"] = {"value": vix.value, "basis": vix.basis, "at": vix.at.isoformat()}
        payload["one_sigma_points"] = round(one_sigma, 2)

    near = chain.near
    straddle_move: float | None = None
    if near is not None and near.straddle:
        days = trading_days_to(trade_date, near.expiry)
        straddle_move = near.straddle / math.sqrt(days)
        levels += [
            Level(reference + straddle_move, "Straddle +1d", LevelKind.BAND, MODULE),
            Level(reference - straddle_move, "Straddle -1d", LevelKind.BAND, MODULE),
        ]
        items.append(
            {
                "name": "Straddle move (1d)",
                "value": round(straddle_move, 1),
                "note": f"{near.straddle:.0f} / sqrt({days}d)",
            }
        )
        payload["straddle"] = {
            "premium": near.straddle,
            "atm": near.atm,
            "expiry": near.expiry.isoformat(),
            "trading_days": days,
            "one_day_points": round(straddle_move, 2),
        }

    implied, implied_basis = (
        (near.atm_iv, f"ATM IV {near.expiry.isoformat()}")
        if near is not None and near.atm_iv
        else (vix.value, "India VIX")
        if vix_ok and vix is not None
        else (None, "")
    )
    closes = [bar.close for bar in completed]
    returns = [math.log(b / a) for a, b in pairwise(closes) if a > 0 and b > 0][
        -config.realised_sessions :
    ]
    realised = (
        stdev(returns) * math.sqrt(config.trading_days) * 100.0
        if len(returns) >= config.realised_sessions
        else None
    )
    ratio = realised / implied if realised is not None and implied else None
    pricing = (
        "UNKNOWN"
        if ratio is None
        else "RICH"
        if ratio < config.rich_ratio
        else "CHEAP"
        if ratio > config.cheap_ratio
        else "FAIR"
    )
    items += [
        {"name": "Realised 5d (ann.)", "value": None if realised is None else round(realised, 2)},
        {
            "name": "Realised / implied",
            "value": None if ratio is None else round(ratio, 2),
            "note": implied_basis,
        },
    ]

    for item, key, detail in (_skew(near, chain.previous), _term(near, chain.monthly, config)):
        if item is not None:
            items.append(item)
            payload[key] = detail

    history = vix_daily.closes()[-config.percentile_sessions :] if vix_daily else []
    percentile = percentile_rank(vix.value, history) if vix_ok and vix is not None else None
    items.append(
        {"name": "VIX percentile (1y)", "value": None if percentile is None else round(percentile)}
    )

    move_pct = (
        daily_pct
        if daily_pct is not None
        else (straddle_move / reference * 100 if straddle_move else 0.0)
    )
    data_ts = near.captured_at if near is not None else (vix.at if vix is not None else None)
    payload.update(
        {
            "pricing": pricing,
            "implied": {"value": implied, "basis": implied_basis},
            "formula": (
                "1SD = ref x VIX / 100 / sqrt(252); straddle 1d = (ATM CE + PE) / "
                "sqrt(trading days to expiry); realised = stdev(5 log returns) x sqrt(252); "
                "skew = IV(25-delta put) - IV(25-delta call)"
            ),
        }
    )
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=None,
        label=f"±{move_pct:.2f}% · {pricing}",
        confidence=1.0 if near is not None or (vix is not None and vix.basis == "live") else 0.8,
        stale=False,
        data_ts=data_ts,
        items=tuple(items),
        levels=tuple(levels),
        payload=payload,
    )


def _skew(
    near: ChainFacts | None, previous: ChainFacts | None
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    now_skew, before_skew = skew(near), skew(previous)
    if now_skew is None:
        return None, "skew", {}
    change = None if before_skew is None else now_skew - before_skew
    item = {
        "name": "25-delta skew (P-C)",
        "value": round(now_skew, 2),
        "note": "" if change is None else f"{change:+.2f} vs last session",
    }
    return item, "skew", {"now": now_skew, "previous": before_skew, "change": change}


def _term(
    near: ChainFacts | None, monthly: ChainFacts | None, config: VolatilityConfig
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    if (
        near is None
        or monthly is None
        or not near.atm_iv
        or not monthly.atm_iv
        or monthly.expiry == near.expiry
    ):
        return None, "term", {}
    spread = monthly.atm_iv - near.atm_iv
    shape = (
        "CONTANGO"
        if spread > config.term_flat_points
        else "BACKWARDATION"
        if spread < -config.term_flat_points
        else "FLAT"
    )
    item = {"name": "Term (monthly - weekly IV)", "value": round(spread, 2), "note": shape}
    detail = {"weekly": near.atm_iv, "monthly": monthly.atm_iv, "spread": spread, "shape": shape}
    return item, "term", detail
