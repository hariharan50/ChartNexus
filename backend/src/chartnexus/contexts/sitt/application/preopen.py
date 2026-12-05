"""Pre-open capture (09:00-09:08 IST): the equilibrium price is the open.

Stored as readings keyed ``PRE_<SYMBOL>`` (value = equilibrium price, change =
% vs the previous close), so the Gap Engine reads them like any other input.
Outside the pre-open window the job does nothing: before 09:00 the broker's
price is still yesterday's close, and after 09:15 it is the market.
"""

from __future__ import annotations

from datetime import time

from chartnexus.contexts.sitt.application.ports import (
    Clock,
    IndexWeights,
    PreOpenSource,
    ReadingStore,
)
from chartnexus.contexts.sitt.domain.clock import is_trading_day
from chartnexus.contexts.sitt.domain.config import IST, UNDERLYINGS, SittConfig, Unit
from chartnexus.contexts.sitt.domain.readings import MacroReading

PREFIX = "PRE_"
_START = time(9, 0)
_END = time(9, 15)


def heavyweights(weights: IndexWeights, underlying: str, count: int) -> list[tuple[str, float]]:
    table = weights.weights(underlying)
    return sorted(table.items(), key=lambda item: -item[1])[:count]


class CapturePreOpen:
    def __init__(
        self,
        *,
        source: PreOpenSource,
        store: ReadingStore,
        weights: IndexWeights,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._source = source
        self._store = store
        self._weights = weights
        self._clock = clock
        self._config = config

    async def __call__(self, *, force: bool = False) -> str:
        now = self._clock.now()
        local = now.astimezone(IST)
        in_window = is_trading_day(local.date(), self._config.holidays) and (
            _START <= local.time() < _END
        )
        if not in_window and not force:
            return "outside the pre-open window"
        symbols = list(UNDERLYINGS)
        for underlying in UNDERLYINGS:
            symbols += [
                symbol
                for symbol, _ in heavyweights(
                    self._weights, underlying, self._config.gap.heavyweights
                )
                if symbol not in symbols
            ]
        quotes = await self._source.quotes(symbols)
        readings = [
            MacroReading(
                key=f"{PREFIX}{symbol}"[:16],
                value=price,
                data_ts=now,
                chg_since_close=(price - previous) / previous * 100 if previous else None,
                unit=Unit.PERCENT,
                zscore=None,
                source="preopen",
                stale=False,
                base_value=previous,
            )
            for symbol, (price, previous) in quotes.items()
            # Equal to the close to the paisa: the broker has not discovered a
            # pre-open price yet (it still shows yesterday's close).
            if price != previous
        ]
        if readings:
            await self._store.save(readings)
        return f"pre-open {len(readings)}/{len(symbols)} quotes"
