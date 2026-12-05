"""Institutional flow facts SITT keeps per session (NSE publications)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class FlowDay:
    """One session. Cash in rupees crore (net = buy - sell); positions in
    contracts from the participant-wise OI file. Any field may be missing:
    the two publications arrive separately."""

    session: date
    fii_cash: float | None = None
    dii_cash: float | None = None
    fii_fut_long: int | None = None
    fii_fut_short: int | None = None
    fii_call_long: int | None = None
    fii_call_short: int | None = None
    fii_put_long: int | None = None
    fii_put_short: int | None = None

    @property
    def fii_fut_net(self) -> int | None:
        if self.fii_fut_long is None or self.fii_fut_short is None:
            return None
        return self.fii_fut_long - self.fii_fut_short

    @property
    def fii_long_ratio(self) -> float | None:
        if self.fii_fut_long is None or self.fii_fut_short is None:
            return None
        gross = self.fii_fut_long + self.fii_fut_short
        return self.fii_fut_long / gross if gross else None

    @property
    def fii_options_net(self) -> int | None:
        """Net bullish index-option contracts: calls held net minus puts held net."""
        call_long, call_short = self.fii_call_long, self.fii_call_short
        put_long, put_short = self.fii_put_long, self.fii_put_short
        if call_long is None or call_short is None or put_long is None or put_short is None:
            return None
        return (call_long - call_short) - (put_long - put_short)


@dataclass(frozen=True, slots=True)
class BuildUp:
    """The index future's OI build-up, session over session."""

    state: str  # long_buildup | short_buildup | short_covering | long_unwinding | neutral
    price_pct: float | None
    oi_pct: float | None
    at: datetime
    session: date
