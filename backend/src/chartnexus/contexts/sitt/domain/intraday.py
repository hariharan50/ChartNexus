"""One session from 1-minute bars: its profile, its gap and its label (SPEC §5.F, §5.I).

Pure functions over :class:`MinuteBar`. The backfill turns five years of
bars into one :class:`DayRecord` per session; the Structure engine reads the
last record's profile and the Day-Type Predictor matches on all of them.

Market profile here is **time at price** (TPO): Kite's index candles carry no
volume, so each minute adds one unit, spread evenly over the price buckets
its high-low range covers. POC is the busiest bucket; the value area grows
from the POC, taking the busier of the two neighbouring buckets each step,
until it holds ``value_area`` of the time.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from chartnexus.contexts.sitt.domain.config import IST, DayTypeConfig, ProfileConfig

GAP_CHECK = time(10, 30)


@dataclass(frozen=True, slots=True)
class MinuteBar:
    """``ts`` is the bar's opening minute (UTC-aware)."""

    ts: datetime
    open: float
    high: float
    low: float
    close: float


class DayLabel(StrEnum):
    TREND = "trend"
    RANGE = "range"
    TRAP = "trap"
    #: None of the three: a normal, rotational or one-sided-but-small day.
    OTHER = "other"


class Shape(StrEnum):
    #: POC high in the range: buying early, then balance above (short covering).
    P = "P"
    #: POC low in the range: selling, then balance below (long liquidation).
    B = "b"
    #: POC near the middle: balanced.
    D = "D"
    TREND = "TREND"


@dataclass(frozen=True, slots=True)
class Profile:
    poc: float
    vah: float
    val: float
    #: Bucket price → minutes (fractional), oldest first by price.
    counts: tuple[tuple[float, float], ...]
    tick: float


@dataclass(frozen=True, slots=True)
class DayRecord:
    """One session, computed once from its minute bars."""

    underlying: str
    day: date
    open: float
    high: float
    low: float
    close: float
    prev_close: float | None
    ib_high: float
    ib_low: float
    poc: float
    vah: float
    val: float
    shape: Shape
    label: DayLabel
    #: India VIX close of the session before (the morning's VIX bucket).
    prev_vix: float | None
    #: Previous session's CPR width, % of its pivot.
    cpr_width_pct: float | None
    expiry: bool
    filled_1030: bool | None
    filled_close: bool | None
    bars: int

    @property
    def gap_pct(self) -> float | None:
        if not self.prev_close:
            return None
        return (self.open - self.prev_close) / self.prev_close * 100

    @property
    def range_pct(self) -> float:
        return (self.high - self.low) / self.open * 100 if self.open else 0.0

    @property
    def up_close(self) -> bool:
        return self.close > (self.prev_close if self.prev_close else self.open)


def session_days(bars: Sequence[MinuteBar]) -> dict[date, list[MinuteBar]]:
    """Bars grouped by IST session date, each list oldest first."""
    out: dict[date, list[MinuteBar]] = {}
    for bar in sorted(bars, key=lambda b: b.ts):
        out.setdefault(bar.ts.astimezone(IST).date(), []).append(bar)
    return out


def tpo_profile(bars: Sequence[MinuteBar], *, tick: float, value_area: float) -> Profile | None:
    if not bars or tick <= 0:
        return None
    counts: dict[float, float] = {}
    for bar in bars:
        low_bucket = math.floor(bar.low / tick)
        high_bucket = math.floor(bar.high / tick)
        buckets = range(low_bucket, high_bucket + 1)
        share = 1.0 / len(buckets)
        for bucket in buckets:
            price = bucket * tick
            counts[price] = counts.get(price, 0.0) + share
    prices = sorted(counts)
    total = sum(counts.values())
    # Busiest bucket; on a tie, the one nearest the middle of the range.
    middle = (prices[0] + prices[-1]) / 2
    poc_i = max(range(len(prices)), key=lambda i: (counts[prices[i]], -abs(prices[i] - middle)))
    lo = hi = poc_i
    held = counts[prices[poc_i]]
    while held < value_area * total and (lo > 0 or hi < len(prices) - 1):
        below = counts[prices[lo - 1]] if lo > 0 else -1.0
        above = counts[prices[hi + 1]] if hi < len(prices) - 1 else -1.0
        if above >= below:
            hi += 1
            held += above
        else:
            lo -= 1
            held += below
    return Profile(
        poc=prices[poc_i] + tick / 2,
        vah=prices[hi] + tick,
        val=prices[lo],
        counts=tuple((price, round(counts[price], 3)) for price in prices),
        tick=tick,
    )


def label_day(
    *,
    high: float,
    low: float,
    close: float,
    ib_high: float,
    ib_low: float,
    first_break: str | None,
    sigma: float | None,
    config: DayTypeConfig,
) -> DayLabel:
    """SPEC §5.I. ``sigma`` is the expected 1-day move in points (None: unknown).
    ``first_break`` is the side of the first hour's range price left first
    (``"up"`` / ``"down"``; ``None``: never, or both in one minute).

    * TRAP: broke the first hour's range one way first, closed beyond the other side.
    * TREND: close in the top or bottom 20% of the range, and range > 1 sigma.
    * RANGE: range < 1 sigma, close in the middle 60%.
    """
    span = high - low
    if span <= 0:
        return DayLabel.RANGE
    if (first_break == "up" and close < ib_low) or (first_break == "down" and close > ib_high):
        return DayLabel.TRAP
    position = (close - low) / span
    edge = config.trend_close_share
    middle_lo = (1 - config.range_middle_share) / 2
    if sigma is not None:
        if span > sigma and (position >= 1 - edge or position <= edge):
            return DayLabel.TREND
        if span < sigma and middle_lo <= position <= 1 - middle_lo:
            return DayLabel.RANGE
    return DayLabel.OTHER


def shape_of(
    profile: Profile, *, high: float, low: float, label: DayLabel, config: ProfileConfig
) -> Shape:
    if label is DayLabel.TREND:
        return Shape.TREND
    span = high - low
    position = (profile.poc - low) / span if span > 0 else 0.5
    if position >= config.shape_p_from:
        return Shape.P
    if position < config.shape_b_below:
        return Shape.B
    return Shape.D


def expected_move(prev_close: float | None, prev_vix: float | None) -> float | None:
    """1-day 1-sigma move in points from India VIX: close x VIX / sqrt(252)."""
    if not prev_close or not prev_vix:
        return None
    return prev_close * prev_vix / 100 / math.sqrt(252)


def cpr_width_pct(high: float, low: float, close: float) -> float:
    pivot = (high + low + close) / 3
    bc = (high + low) / 2
    tc = 2 * pivot - bc
    return abs(tc - bc) / pivot * 100 if pivot else 0.0


def build_record(
    *,
    underlying: str,
    day: date,
    bars: Sequence[MinuteBar],
    prev: DayRecord | None,
    prev_daily: tuple[float, float, float] | None,
    prev_vix: float | None,
    profile_config: ProfileConfig,
    daytype_config: DayTypeConfig,
) -> DayRecord | None:
    """One session's record, or ``None`` with no bars.

    ``prev_daily`` is the previous session's (high, low, close) from the
    daily series; it is used when there is no previous record (the first
    backfilled day) and for the CPR width.
    """
    if not bars:
        return None
    ordered = sorted(bars, key=lambda b: b.ts)
    first = ordered[0]
    ib_end = first.ts + timedelta(minutes=profile_config.ib_minutes)
    ib = [bar for bar in ordered if bar.ts < ib_end]
    high = max(bar.high for bar in ordered)
    low = min(bar.low for bar in ordered)
    close = ordered[-1].close
    prev_close = prev.close if prev is not None else (prev_daily[2] if prev_daily else None)
    profile = tpo_profile(
        ordered, tick=profile_config.tick_for(underlying), value_area=profile_config.value_area
    )
    if profile is None:
        return None
    ib_high, ib_low = max(bar.high for bar in ib), min(bar.low for bar in ib)
    label = label_day(
        high=high,
        low=low,
        close=close,
        ib_high=ib_high,
        ib_low=ib_low,
        first_break=first_break(ordered[len(ib) :], ib_high, ib_low),
        sigma=expected_move(prev_close, prev_vix),
        config=daytype_config,
    )
    filled_1030, filled_close = gap_fills(ordered, prev_close)
    if prev is not None:
        width: float | None = cpr_width_pct(prev.high, prev.low, prev.close)
    elif prev_daily is not None:
        width = cpr_width_pct(*prev_daily)
    else:
        width = None
    return DayRecord(
        underlying=underlying,
        day=day,
        open=first.open,
        high=high,
        low=low,
        close=close,
        prev_close=prev_close,
        ib_high=ib_high,
        ib_low=ib_low,
        poc=profile.poc,
        vah=profile.vah,
        val=profile.val,
        shape=shape_of(profile, high=high, low=low, label=label, config=profile_config),
        label=label,
        prev_vix=prev_vix,
        cpr_width_pct=width,
        expiry=daytype_config.expiry_weekday(underlying, day) == day.weekday(),
        filled_1030=filled_1030,
        filled_close=filled_close,
        bars=len(ordered),
    )


def first_break(after_ib: Sequence[MinuteBar], ib_high: float, ib_low: float) -> str | None:
    """The side of the initial balance price left first, from the bars after it."""
    for bar in after_ib:
        up, down = bar.high > ib_high, bar.low < ib_low
        if up and down:
            return None  # one outside minute: the order is unknowable
        if up:
            return "up"
        if down:
            return "down"
    return None


def gap_fills(
    bars: Sequence[MinuteBar], prev_close: float | None
) -> tuple[bool | None, bool | None]:
    """Whether a gap was filled (price back to the previous close) by 10:30 and by the close.

    ``None`` when there is no previous close or no gap (opened at it).
    """
    if not bars or not prev_close:
        return None, None
    open_ = bars[0].open
    if open_ == prev_close:
        return None, None
    up = open_ > prev_close

    def touched(window: Sequence[MinuteBar]) -> bool:
        if up:
            return any(bar.low <= prev_close for bar in window)
        return any(bar.high >= prev_close for bar in window)

    morning = [bar for bar in bars if bar.ts.astimezone(IST).time() < GAP_CHECK]
    return touched(morning), touched(bars)


def naked_pocs(records: Sequence[DayRecord], lookback: int) -> list[DayRecord]:
    """Sessions among the last ``lookback`` whose POC no later session traded through."""
    ordered = sorted(records, key=lambda r: r.day)
    recent = ordered[-lookback:]
    out: list[DayRecord] = []
    for i, record in enumerate(recent):
        later = recent[i + 1 :]
        if not later:
            # The last session's POC is the "previous day POC", not a naked one.
            continue
        if all(not (day.low <= record.poc <= day.high) for day in later):
            out.append(record)
    return out
