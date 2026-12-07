"""Price structure, computed in code so STRYX's triggers rest on facts, not eyeballing.

Pure maths over plain bars (no framework, no I/O). The setup-scan tool feeds it
candles and folds the result into STRYX's prompt; the confluence score and the
style triggers read it.

* **Swings**: fractal highs/lows (a bar higher/lower than ``SWING_SPAN`` bars on
  each side).
* **Trend**: the last two swing highs and lows — higher highs and higher lows is
  up, lower highs and lower lows is down, anything else is a range.
* **BOS / CHoCH**: the latest close beyond the most recent swing. In the trend's
  direction it is a break of structure (continuation); against it, a change of
  character (the first sign of a turn).
* **Sweep**: the latest bars wicked beyond a swing and closed back inside — a stop
  hunt and reclaim.
* **Range expansion**: the last bar's range against ATR14.
* **ADX14** (Wilder) and whether it is rising.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from chartnexus.shared_kernel.domain import indicators as ind

SWING_SPAN = 2
ATR_PERIOD = 14
ADX_PERIOD = 14
#: How many of the latest bars a sweep may be found in.
SWEEP_LOOKBACK = 3
#: A bar this many ATRs wide is an expansion bar.
EXPANSION_RATIO = 1.5
#: ADX above this is a trending market.
ADX_TRENDING = 25.0


@dataclass(frozen=True, slots=True)
class Bar:
    high: float
    low: float
    close: float
    open: float = 0.0


@dataclass(frozen=True, slots=True)
class Swing:
    index: int
    price: float
    kind: str  # "high" | "low"


@dataclass(frozen=True, slots=True)
class Structure:
    trend: str  # "up" | "down" | "range"
    last_swing_high: float | None
    last_swing_low: float | None
    #: "bos_up" | "bos_down" | "choch_up" | "choch_down" | None
    break_kind: str | None
    break_level: float | None
    #: "bull" (swept a low, reclaimed) | "bear" (swept a high, reclaimed) | None
    sweep: str | None
    sweep_level: float | None
    atr: float | None
    expansion: float | None  # last bar range / ATR
    adx: float | None
    adx_rising: bool
    #: Distance of the last close from the broken level, in ATRs.
    extension_atr: float | None
    last_close: float | None

    @property
    def direction(self) -> str | None:
        """'up' / 'down' from the latest break, else the trend, else None."""
        if self.break_kind:
            return "up" if self.break_kind.endswith("up") else "down"
        return self.trend if self.trend != "range" else None


def swings(bars: Sequence[Bar], span: int = SWING_SPAN) -> list[Swing]:
    """Fractal pivots. Strictly beyond the bars on the left, at least level with the
    bars on the right, so two bars tying at a top make ONE swing, not two."""
    found: list[Swing] = []
    for i in range(span, len(bars) - span):
        left, right = bars[i - span : i], bars[i + 1 : i + span + 1]
        if all(bars[i].high > b.high for b in left) and all(bars[i].high >= b.high for b in right):
            found.append(Swing(i, bars[i].high, "high"))
        if all(bars[i].low < b.low for b in left) and all(bars[i].low <= b.low for b in right):
            found.append(Swing(i, bars[i].low, "low"))
    return found


def atr(bars: Sequence[Bar], period: int = ATR_PERIOD) -> float | None:
    return ind.atr([b.high for b in bars], [b.low for b in bars], [b.close for b in bars], period)


def adx(bars: Sequence[Bar], period: int = ADX_PERIOD) -> tuple[float | None, bool]:
    """ADX (Wilder) and whether it rose over the last 3 bars."""
    highs, lows, closes = [b.high for b in bars], [b.low for b in bars], [b.close for b in bars]
    now = ind.adx(highs, lows, closes, period)
    before = ind.adx(highs[:-3], lows[:-3], closes[:-3], period) if len(bars) > 3 else None  # noqa: PLR2004
    return now, now is not None and before is not None and now > before


def analyse(bars: Sequence[Bar]) -> Structure:
    """Read the structure of one timeframe's bars (oldest first)."""
    pivots = swings(bars)
    highs = [s for s in pivots if s.kind == "high"]
    lows = [s for s in pivots if s.kind == "low"]
    trend = _trend(highs, lows)
    last_high = highs[-1].price if highs else None
    last_low = lows[-1].price if lows else None
    close = bars[-1].close if bars else None

    break_kind: str | None = None
    break_level: float | None = None
    if close is not None:
        if last_high is not None and close > last_high:
            break_kind = "bos_up" if trend != "down" else "choch_up"
            break_level = last_high
        elif last_low is not None and close < last_low:
            break_kind = "bos_down" if trend != "up" else "choch_down"
            break_level = last_low

    sweep, sweep_level = _sweep(bars, highs, lows)
    average = atr(bars)
    expansion = None
    if average and bars:
        expansion = (bars[-1].high - bars[-1].low) / average
    adx_value, adx_up = adx(bars)
    extension = None
    if break_level is not None and average and close is not None:
        extension = abs(close - break_level) / average
    return Structure(
        trend=trend,
        last_swing_high=last_high,
        last_swing_low=last_low,
        break_kind=break_kind,
        break_level=break_level,
        sweep=sweep,
        sweep_level=sweep_level,
        atr=average,
        expansion=expansion,
        adx=adx_value,
        adx_rising=adx_up,
        extension_atr=extension,
        last_close=close,
    )


def ema_trend(closes: Sequence[float]) -> str:
    """Higher-timeframe trend: close above EMA20 above EMA50 is up, the mirror down."""
    fast, slow = ind.ema(closes, 20), ind.ema(closes, 50)
    if fast is None or slow is None or not closes:
        return "range"
    last = closes[-1]
    if last > fast > slow:
        return "up"
    if last < fast < slow:
        return "down"
    return "range"


def _trend(highs: list[Swing], lows: list[Swing]) -> str:
    if len(highs) < 2 or len(lows) < 2:  # noqa: PLR2004
        return "range"
    hh = highs[-1].price > highs[-2].price
    hl = lows[-1].price > lows[-2].price
    if hh and hl:
        return "up"
    if not hh and not hl:
        return "down"
    return "range"


def _sweep(
    bars: Sequence[Bar], highs: list[Swing], lows: list[Swing]
) -> tuple[str | None, float | None]:
    """A recent bar that wicked through a prior swing and closed back inside it."""
    start = max(0, len(bars) - SWEEP_LOOKBACK)
    for i in range(len(bars) - 1, start - 1, -1):
        bar = bars[i]
        prior_lows = [s for s in lows if s.index < i - SWING_SPAN]
        prior_highs = [s for s in highs if s.index < i - SWING_SPAN]
        if prior_lows:
            level = prior_lows[-1].price
            if bar.low < level < bar.close:
                return "bull", level
        if prior_highs:
            level = prior_highs[-1].price
            if bar.high > level > bar.close:
                return "bear", level
    return None, None
