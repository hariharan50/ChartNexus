"""Grading a STRYX call against what the market then did, and the track record.

Pure. The journal stores each call's underlying levels; the grader walks the
1-minute bars after the call and reports the first thing that happened:

* ``not_triggered`` — price never traded into the entry zone;
* ``stop`` — the stop was hit before any target;
* ``target1`` / ``target2`` — the furthest target reached before the stop;
* ``expired`` — triggered, but neither stop nor target 1 by the session close.

A bar that touches the stop and a target together counts as the stop: one-minute
bars do not say which came first, and the conservative read is the honest one.
MFE / MAE are the best and worst excursions after the fill, in index points.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

_IST = timezone(timedelta(hours=5, minutes=30))
SESSION_CLOSE = time(15, 30)

OUTCOMES = ("target2", "target1", "stop", "not_triggered", "expired")
WINS = frozenset({"target1", "target2"})
#: A style needs this many graded calls before its record changes the gate.
MIN_GRADED = 10
#: A style winning less often than this is "weak" and must clear a higher score.
WEAK_WIN_RATE = 0.40

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass(frozen=True, slots=True)
class Levels:
    direction: str  # "long" | "short"
    entry_low: float
    entry_high: float
    stop: float
    target1: float | None
    target2: float | None

    @property
    def fill(self) -> float:
        return (self.entry_low + self.entry_high) / 2


@dataclass(frozen=True, slots=True)
class PriceBar:
    at: datetime
    high: float
    low: float
    close: float


@dataclass(frozen=True, slots=True)
class Outcome:
    result: str
    points: float | None  # signed for the call's direction
    mfe: float | None
    mae: float | None
    final: bool  # False while the session that could still change it is open


@dataclass(frozen=True, slots=True)
class StyleRecord:
    style: str
    graded: int
    wins: int
    avg_points: float

    @property
    def win_rate(self) -> float:
        return self.wins / self.graded if self.graded else 0.0

    @property
    def weak(self) -> bool:
        return self.graded >= MIN_GRADED and self.win_rate < WEAK_WIN_RATE


def numbers(text: str | None) -> list[float]:
    """Every number in a level string: "25,735 - 25,750 (on a break)" -> [25735, 25750]."""
    return [float(m.replace(",", "")) for m in _NUMBER.findall(text or "")]


def levels(
    direction: str | None,
    entry: str | None,
    stop: str | None,
    target1: str | None,
    target2: str | None,
) -> Levels | None:
    """The call's underlying levels, or None when they can't be read or don't make sense."""
    if direction not in ("long", "short"):
        return None
    zone, stops = numbers(entry), numbers(stop)
    if not zone or not stops:
        return None
    t1_found, t2_found = numbers(target1), numbers(target2)
    t1 = t1_found[0] if t1_found else None
    t2 = t2_found[0] if t2_found else None
    low, high = min(zone[:2]), max(zone[:2])
    lv = Levels(direction, low, high, stops[0], t1, t2)
    # A stop on the wrong side means the numbers are premiums or a typo: don't grade.
    if direction == "long" and lv.stop >= lv.entry_low:
        return None
    if direction == "short" and lv.stop <= lv.entry_high:
        return None
    return lv


def grade(lv: Levels, bars: Sequence[PriceBar], *, now: datetime) -> Outcome:
    """Walk the bars after the call (oldest first) and report the outcome."""
    long = lv.direction == "long"
    filled = False
    best = worst = 0.0
    reached = None
    for bar in bars:
        if not filled:
            if bar.low <= lv.entry_high and bar.high >= lv.entry_low:
                filled = True
            else:
                continue
        fav = (bar.high - lv.fill) if long else (lv.fill - bar.low)
        adv = (bar.low - lv.fill) if long else (lv.fill - bar.high)
        best, worst = max(best, fav), min(worst, adv)
        hit_stop = bar.low <= lv.stop if long else bar.high >= lv.stop
        if hit_stop:
            if reached and lv.target1 is not None:
                # Target 1 came first (the stop then trails to cost): a win at T1.
                return Outcome("target1", _pts(lv, lv.target1), best, worst, final=True)
            return Outcome("stop", _pts(lv, lv.stop), best, worst, final=True)
        if lv.target2 is not None and _beyond(bar, lv.target2, long):
            return Outcome("target2", _pts(lv, lv.target2), best, worst, final=True)
        if lv.target1 is not None and _beyond(bar, lv.target1, long):
            reached = "target1"
    closed = _session_over(bars, now)
    if not filled:
        return Outcome("not_triggered", None, None, None, final=closed)
    if reached and lv.target1 is not None:
        # Target 1 counts once the session is over or the stop can no longer come first.
        return Outcome("target1", _pts(lv, lv.target1), best, worst, final=closed)
    last = bars[-1].close if bars else lv.fill
    return Outcome("expired", _pts(lv, last), best, worst, final=closed)


def track_record(rows: Sequence[tuple[str | None, str, float | None]]) -> tuple[StyleRecord, ...]:
    """Per-style record from (entry_style, outcome, points) of graded, triggered calls."""
    by_style: dict[str, list[tuple[str, float]]] = {}
    for style, outcome, points in rows:
        if outcome == "not_triggered":
            continue
        by_style.setdefault((style or "Unknown").strip(), []).append((outcome, points or 0.0))
    records = [
        StyleRecord(
            style=style,
            graded=len(items),
            wins=sum(1 for o, _ in items if o in WINS),
            avg_points=sum(p for _, p in items) / len(items),
        )
        for style, items in by_style.items()
    ]
    return tuple(sorted(records, key=lambda r: r.graded, reverse=True))


def describe(records: Sequence[StyleRecord], days: int) -> str:
    if not records:
        return ""
    lines = [
        f"- {r.style}: {r.wins}/{r.graded} won ({r.win_rate:.0%}), avg {r.avg_points:+.0f} pts"
        + (" — WEAK: fire only at a higher score" if r.weak else "")
        for r in records
    ]
    total = sum(r.graded for r in records)
    wins = sum(r.wins for r in records)
    return f"Last {days} days, {total} triggered LIVE calls, {wins} won:\n" + "\n".join(lines)


def _beyond(bar: PriceBar, level: float, long: bool) -> bool:
    return bar.high >= level if long else bar.low <= level


def _pts(lv: Levels, exit_price: float) -> float:
    return round((exit_price - lv.fill) if lv.direction == "long" else (lv.fill - exit_price), 2)


def _session_over(bars: Sequence[PriceBar], now: datetime) -> bool:
    if not bars:
        local = now.astimezone(_IST)
        return local.time() >= SESSION_CLOSE
    day = bars[0].at.astimezone(_IST).date()
    local = now.astimezone(_IST)
    return local.date() > day or local.time() >= SESSION_CLOSE
