"""Turning a price series into a macro reading.

SITT never scores a raw price. It scores the change **since the India close**
(15:30 IST), because only a move after that close can show up in tomorrow's
open, and it asks how unusual that change is against the same window over the
last twenty sessions.

Pure: the series, the clock and the holiday set are all passed in.
"""

from __future__ import annotations

import bisect
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from chartnexus.contexts.sitt.domain.clock import (
    Mode,
    last_india_close,
    mode_at,
    previous_india_closes,
)
from chartnexus.contexts.sitt.domain.config import IndicatorSpec, ReadingConfig, Unit
from chartnexus.contexts.sitt.domain.scoring import zscore

_BASIS_POINTS_PER_PERCENT = 100.0


@dataclass(frozen=True, slots=True)
class Point:
    at: datetime
    value: float


@dataclass(frozen=True, slots=True)
class Series:
    """Oldest first. ``source`` names the provider that produced it."""

    points: tuple[Point, ...]
    source: str
    #: End-of-day only (FRED): there is no intraday window to compare.
    daily: bool = False


@dataclass(frozen=True, slots=True)
class MacroReading:
    key: str
    value: float
    data_ts: datetime
    #: Since the last India close. Bp for yields, % otherwise.
    chg_since_close: float | None
    unit: Unit
    zscore: float | None
    source: str
    stale: bool
    #: The close value the change is measured from.
    base_value: float | None = None
    base_ts: datetime | None = None


def stale_at(
    reading: MacroReading,
    spec: IndicatorSpec,
    now: datetime,
    holidays: Collection[date] = (),
) -> bool:
    """Stale when stored stale, or when its print is no longer current.

    Decided against the clock at read time: a reading fresh at 10:00 is stale
    at 10:45 if no sweep has replaced it.
    """
    return reading.stale or not is_current(reading.data_ts, spec, now, holidays)


def is_current(
    data_ts: datetime,
    spec: IndicatorSpec,
    now: datetime,
    holidays: Collection[date] = (),
) -> bool:
    """Whether a print still stands for its market at ``now``.

    Within the indicator's freshness window it does. While India is shut
    (outside 09:15-15:30 on a trading day), a print stamped after
    India's last close also does: it already holds the whole move since that
    close, and a market that has stopped for the night or the weekend has
    nothing newer to give (US yields and US VIX every weekday morning, all
    of them over a weekend). A print from before that close carries no move
    since it, so it is stale (an Asian close on a Saturday, say).

    The cost: a feed that freezes after India's close looks like a closed
    market until 09:15. A failed fetch still shows on the feed dots, and in
    session the window applies strictly.
    """
    if now - data_ts <= timedelta(minutes=spec.freshness_minutes):
        return True
    if mode_at(now, holidays) is Mode.LIVE:
        return False
    return data_ts > last_india_close(now, holidays)


def change(latest: float, base: float, unit: Unit) -> float | None:
    """Bp for a yield quoted in percent, % for a price."""
    if unit is Unit.BASIS_POINTS:
        return (latest - base) * _BASIS_POINTS_PER_PERCENT
    if unit is Unit.POINTS:
        return latest - base
    if base == 0:
        return None
    return (latest - base) / base * 100.0


def value_at(points: Sequence[Point], moment: datetime) -> Point | None:
    """The last point at or before ``moment``."""
    stamps = [point.at for point in points]
    index = bisect.bisect_right(stamps, moment)
    return points[index - 1] if index else None


#: How far after the sweep's start a fetched point may be stamped.
FETCH_SLACK = timedelta(minutes=2)


def build_reading(
    spec: IndicatorSpec,
    series: Series,
    *,
    now: datetime,
    holidays: Collection[date],
    config: ReadingConfig,
) -> MacroReading | None:
    """One reading, or ``None`` when the series has nothing at or before ``now``.

    ``now`` is read when the sweep starts; a source that stamps its point with
    the fetch time (NSE IX's GIFT quote) lands a little after it, so points
    up to ``FETCH_SLACK`` later still count.
    """
    points = tuple(point for point in series.points if point.at <= now + FETCH_SLACK)
    if not points:
        return None
    latest = points[-1]
    stale = not is_current(latest.at, spec, now, holidays)

    if series.daily:
        # FRED: one print per day. The change is day over day and no
        # same-window z-score exists. Always shown as delayed (stale).
        previous = points[-2] if len(points) > 1 else None
        return MacroReading(
            key=spec.key,
            value=latest.value,
            data_ts=latest.at,
            chg_since_close=change(latest.value, previous.value, spec.unit) if previous else None,
            unit=spec.unit,
            zscore=None,
            source=series.source,
            stale=True,
            base_value=previous.value if previous else None,
            base_ts=previous.at if previous else None,
        )

    anchor = last_india_close(now, holidays)
    base = value_at(points, anchor)
    moved = change(latest.value, base.value, spec.unit) if base else None

    history = same_window_changes(
        points,
        anchor=anchor,
        now=now,
        spec=spec,
        holidays=holidays,
        sessions=config.zscore_sessions,
    )
    z = zscore(moved, history, min_samples=config.zscore_min_samples) if moved is not None else None
    return MacroReading(
        key=spec.key,
        value=latest.value,
        data_ts=latest.at,
        chg_since_close=moved,
        unit=spec.unit,
        zscore=z,
        source=series.source,
        stale=stale,
        base_value=base.value if base else None,
        base_ts=base.at if base else None,
    )


def same_window_changes(
    points: Sequence[Point],
    *,
    anchor: datetime,
    now: datetime,
    spec: IndicatorSpec,
    holidays: Collection[date],
    sessions: int,
) -> list[float]:
    """The change over the same elapsed window after each of the previous closes.

    Today's window is ``anchor → now``. For each earlier close ``c`` it is
    ``c → c + (now - anchor)``, capped at the next close so windows never
    overlap. A window with no data at either end is skipped, not zero-filled.
    """
    elapsed = now - anchor
    closes = previous_india_closes(anchor, sessions, holidays)
    later = [anchor, *closes]  # later[i] is the close after closes[i]
    out: list[float] = []
    for index, close in enumerate(closes):
        end = min(close + elapsed, later[index])
        start_point = value_at(points, close)
        end_point = value_at(points, end)
        if start_point is None or end_point is None or end_point.at <= start_point.at:
            continue
        moved = change(end_point.value, start_point.value, spec.unit)
        if moved is not None:
            out.append(moved)
    return out
