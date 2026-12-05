"""Daily bars: the slow inputs behind trend, danger zones, OHLC levels and RV.

Keyed by a series name: an indicator key (``BRENT``) or an index (``NIFTY``).
``day`` is the exchange's own trading date for the bar.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class DailyBar:
    day: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True, slots=True)
class DailySeries:
    """Oldest first, one bar per day."""

    key: str
    bars: tuple[DailyBar, ...]
    source: str

    def before(self, day: date) -> tuple[DailyBar, ...]:
        """Completed bars strictly before ``day``."""
        return tuple(bar for bar in self.bars if bar.day < day)

    def closes(self) -> list[float]:
        return [bar.close for bar in self.bars]


def by_key(series: Sequence[DailySeries]) -> dict[str, DailySeries]:
    return {item.key: item for item in series}
