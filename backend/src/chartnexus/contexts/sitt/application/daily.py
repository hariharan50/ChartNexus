"""Keep the daily bars SITT needs: scored macro inputs, India VIX, NIFTY and SENSEX.

Fail soft per series: one that can't be fetched keeps its stored bars. The
sweep calls :meth:`RefreshDaily.ensure_fresh` so a missed night batch heals
itself within a sweep.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta

from chartnexus.contexts.sitt.application.ports import Clock, DailySeriesSource, DailyStore
from chartnexus.contexts.sitt.domain.config import (
    ADR_LOCAL_YAHOO,
    INDEX_YAHOO,
    INDICATORS_BY_KEY,
    SittConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailySeries
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError


@dataclass(frozen=True, slots=True)
class DailyResult:
    saved: tuple[str, ...]
    failed: tuple[str, ...]
    reasons: dict[str, str] = field(default_factory=dict)
    skipped: bool = False


def daily_symbols(config: SittConfig) -> dict[str, str]:
    """Series key → Yahoo symbol."""
    symbols = {key: INDICATORS_BY_KEY[key].yahoo for key in config.daily.indicator_keys}
    symbols.update(INDEX_YAHOO)
    symbols.update(ADR_LOCAL_YAHOO)
    return symbols


class RefreshDaily:
    def __init__(
        self,
        *,
        source: DailySeriesSource,
        store: DailyStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._source = source
        self._store = store
        self._clock = clock
        self._config = config

    async def ensure_fresh(self) -> DailyResult:
        """Refresh only if the stored bars are older than the configured age."""
        last = await self._store.last_fetched()
        limit = timedelta(hours=self._config.daily.refresh_after_hours)
        if last is not None and self._clock.now() - last < limit:
            return DailyResult(saved=(), failed=(), skipped=True)
        return await self()

    async def __call__(self) -> DailyResult:
        limit = asyncio.Semaphore(self._config.sweep.concurrency)

        async def one(key: str, symbol: str) -> DailySeries | str:
            async with limit:
                try:
                    return await self._source.daily(key, symbol)
                except SourceUnavailableError as exc:
                    return str(exc)

        symbols = daily_symbols(self._config)
        outcomes = await asyncio.gather(*(one(k, s) for k, s in symbols.items()))
        good = [item for item in outcomes if isinstance(item, DailySeries) and item.bars]
        reasons = {
            key: item if isinstance(item, str) else "empty"
            for key, item in zip(symbols, outcomes, strict=True)
            if not isinstance(item, DailySeries) or not item.bars
        }
        if good:
            await self._store.save(good)
        return DailyResult(
            saved=tuple(sorted(item.key for item in good)),
            failed=tuple(sorted(reasons)),
            reasons=reasons,
        )
