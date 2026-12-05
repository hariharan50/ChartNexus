"""Nightly adaptive weights for the MPI (SPEC §5.B).

For each scored input: the correlation, over the last 20 sessions, between its
overnight move (India close → 09:15 IST next day) and NIFTY's gap that morning.
``w = base x (0.5 + |corr|)``, renormalised to 1. The input with the highest
|corr| is the "driver of the week". An input without enough history keeps its
base weight (factor 1.0) rather than a guessed one.

Session days come from NIFTY's own daily bars, so exchange holidays are
handled without the (still empty) holiday list.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from itertools import pairwise

from chartnexus.contexts.sitt.domain.clock import at_ist
from chartnexus.contexts.sitt.domain.config import (
    INDIA_CLOSE,
    SESSION_OPEN,
    AdaptiveConfig,
    IndicatorSpec,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar
from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.contexts.sitt.domain.readings import Point, change, value_at
from chartnexus.contexts.sitt.domain.scoring import pearson

_NEUTRAL_FACTOR = 1.0
_FLOOR = 0.5


def nifty_gaps(bars: Sequence[DailyBar]) -> dict[date, float]:
    """Gap % per session: today's open vs the previous session's close."""
    out: dict[date, float] = {}
    for previous, bar in pairwise(bars):
        if previous.close:
            out[bar.day] = (bar.open / previous.close - 1.0) * 100.0
    return out


def overnight_changes(
    spec: IndicatorSpec, points: Sequence[Point], sessions: Sequence[date]
) -> dict[date, float]:
    """The input's move from the previous session's 15:30 IST to 09:15 IST of each session."""
    out: dict[date, float] = {}
    for previous, day in pairwise(sessions):
        start = value_at(points, at_ist(previous, INDIA_CLOSE))
        end = value_at(points, at_ist(day, SESSION_OPEN))
        if start is None or end is None or end.at <= start.at:
            continue
        moved = change(end.value, start.value, spec.unit)
        if moved is not None:
            out[day] = moved
    return out


def compute_adaptive_weights(
    *,
    base: Mapping[str, float],
    changes: Mapping[str, Mapping[date, float]],
    gaps: Mapping[date, float],
    as_of: date,
    config: AdaptiveConfig,
) -> AdaptiveWeights:
    days = sorted(day for day in gaps if day <= as_of)[-config.sessions :]
    correlations: dict[str, float | None] = {}
    samples: dict[str, int] = {}
    raw: dict[str, float] = {}
    for key, weight in base.items():
        moves = changes.get(key, {})
        paired = [(moves[day], gaps[day]) for day in days if day in moves]
        samples[key] = len(paired)
        corr = (
            pearson([x for x, _ in paired], [y for _, y in paired])
            if len(paired) >= config.min_samples
            else None
        )
        correlations[key] = None if corr is None else round(corr, 4)
        factor = _NEUTRAL_FACTOR if corr is None else _FLOOR + abs(corr)
        raw[key] = weight * factor
    total = sum(raw.values())
    weights = {key: value / total for key, value in raw.items()} if total else dict(base)
    known = {key: abs(c) for key, c in correlations.items() if c is not None}
    driver = max(known, key=known.__getitem__) if known else None
    return AdaptiveWeights(
        as_of=as_of,
        weights=weights,
        correlations=correlations,
        samples=samples,
        driver=driver,
    )


def latest_session_before(bars: Sequence[DailyBar], moment: datetime) -> DailyBar | None:
    """The last bar whose 15:30 IST close is at or before ``moment``."""
    done = [bar for bar in bars if at_ist(bar.day, INDIA_CLOSE) <= moment]
    return done[-1] if done else None
