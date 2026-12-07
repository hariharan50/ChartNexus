"""Volatility read for ``get_volatility``: straddle move, skew and a premium verdict.

Pure arithmetic over numbers the tool has already fetched, so it is unit-testable
without a broker.

* **Expected move**: the ATM straddle (call + put premium) is roughly what the
  market prices the move to expiry at; quoted in points and as % of spot.
* **Skew**: ATM put IV minus call IV. Positive means puts are bid (downside fear).
* **Verdict**: IV rank over the covered sessions decides cheap / fair / expensive
  once there are enough sessions; otherwise today's intraday IV percentile (a
  weaker basis, and named as such); with neither, it says it cannot tell rather than guessing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

#: Fewer archived sessions than this and an IV rank says little.
MIN_SESSIONS = 10
CHEAP_BELOW = 30.0
EXPENSIVE_ABOVE = 70.0
AVERAGE_SESSIONS = 20


@dataclass(frozen=True, slots=True)
class IvContext:
    current: float | None
    average: float | None  # mean of the last AVERAGE_SESSIONS sessions
    rank: float | None  # 0-100 position of current between min and max
    sessions: int


def expected_move(call_price: float | None, put_price: float | None) -> float | None:
    if call_price is None or put_price is None:
        return None
    return call_price + put_price


def skew(call_iv: float | None, put_iv: float | None) -> float | None:
    if call_iv is None or put_iv is None:
        return None
    return put_iv - call_iv


def iv_context(history: Sequence[float], current: float | None) -> IvContext:
    """Where today's ATM IV sits against the archived daily readings."""
    sessions = len(history)
    if current is None:
        current = history[-1] if history else None
    recent = list(history[-AVERAGE_SESSIONS:])
    average = sum(recent) / len(recent) if recent else None
    rank: float | None = None
    if current is not None and sessions >= MIN_SESSIONS:
        low, high = min(history), max(history)
        rank = 50.0 if high == low else max(0.0, min(100.0, (current - low) / (high - low) * 100))
    return IvContext(current=current, average=average, rank=rank, sessions=sessions)


def verdict(context: IvContext, iv_percentile: float | None) -> str:
    """Cheap / fair / expensive, with the basis named."""
    score, basis = context.rank, f"IV rank over {context.sessions} sessions"
    if score is None and iv_percentile is not None:
        score, basis = iv_percentile, "today's intraday IV percentile only"
    if score is None:
        return "not enough IV history to call premiums cheap or expensive"
    if score < CHEAP_BELOW:
        word = "cheap (option buying is favoured on cost)"
    elif score > EXPENSIVE_ABOVE:
        word = "expensive (buyers pay up; decay hurts more)"
    else:
        word = "fair"
    return f"premiums {word}: {score:.0f}/100 by {basis}"
