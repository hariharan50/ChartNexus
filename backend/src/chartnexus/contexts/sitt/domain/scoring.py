"""Shared scoring arithmetic: band tables, rescaling, z-scores, trend.

Every engine builds on these, so a threshold behaves the same in the macro
module as in the gap module, and each is pinned by a fixture test.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from chartnexus.contexts.sitt.domain.config import BandTable
from chartnexus.contexts.sitt.domain.result import SCORE_MAX, SCORE_MIN

MAX_INDICATOR_SCORE = 2


def band_score(change: float, table: BandTable, *, up_is_bearish: bool) -> int:
    """Map a change onto -2..+2.

    ``|change| <= flat`` is 0, ``<= strong`` is 1, beyond is 2. Positive means
    bullish for Indian equities, so an up move on a bearish-when-up indicator
    (crude, yields) scores negative.
    """
    magnitude = abs(change)
    if magnitude <= table.flat:
        return 0
    size = 1 if magnitude <= table.strong else MAX_INDICATOR_SCORE
    bullish = (change < 0) if up_is_bearish else (change > 0)
    return size if bullish else -size


def rescale(weighted: float, max_abs: float) -> float:
    """Scale a weighted sum onto -100..+100, clamped."""
    if max_abs <= 0:
        return 0.0
    value = weighted / max_abs * SCORE_MAX
    return max(SCORE_MIN, min(SCORE_MAX, value))


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean of nothing")
    return sum(values) / len(values)


def stdev(values: Sequence[float]) -> float:
    """Sample standard deviation (n - 1)."""
    if len(values) < 2:  # noqa: PLR2004 - a spread needs two points
        return 0.0
    centre = mean(values)
    return math.sqrt(sum((v - centre) ** 2 for v in values) / (len(values) - 1))


def zscore(value: float, history: Sequence[float], *, min_samples: int) -> float | None:
    """How unusual ``value`` is against ``history``; ``None`` if it can't be told."""
    if len(history) < min_samples:
        return None
    spread = stdev(history)
    if spread == 0:
        return None
    return (value - mean(history)) / spread


def sma_trend(closes: Sequence[float], *, period: int, slope_lookback: int) -> int:
    """+1 above a rising SMA, -1 below a falling one, else 0. Raw direction only.

    The caller applies the indicator's sign (for crude, an uptrend is bearish).
    """
    if period <= 0 or slope_lookback <= 0 or len(closes) < period + slope_lookback:
        return 0
    now_sma = mean(closes[-period:])
    then_sma = mean(closes[-period - slope_lookback : -slope_lookback])
    last = closes[-1]
    if last > now_sma > then_sma:
        return 1
    if last < now_sma < then_sma:
        return -1
    return 0


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Correlation of two equal-length samples; ``None`` if either is flat."""
    if len(xs) != len(ys):
        raise ValueError("pearson needs equal-length samples")
    if len(xs) < 2:  # noqa: PLR2004 - a correlation needs two points
        return None
    mx, my = mean(xs), mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def percentile_rank(value: float, history: Sequence[float]) -> float | None:
    """Share of ``history`` at or below ``value``, 0..100."""
    if not history:
        return None
    return sum(1 for item in history if item <= value) / len(history) * 100.0
