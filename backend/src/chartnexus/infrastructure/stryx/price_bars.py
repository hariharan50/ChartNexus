"""One-minute bars for grading STRYX calls, read through the caller's own broker.

Implements the STRYX ``PriceBarsPort`` over ``market_data``'s history use case.
Simulated (mock) bars are never returned: grading a real call against invented
prices would corrupt the track record, so a mock read grades nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime

from chartnexus.contexts.market_data.api.dependencies import MarketServices
from chartnexus.contexts.market_data.application.queries import HistoryQuery
from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import CandleInterval, DataSource
from chartnexus.contexts.stryx.domain.grading import PriceBar
from chartnexus.shared_kernel.types.identifiers import TenantId


class MarketPriceBars:
    def __init__(self, market: MarketServices, *, now: object = None) -> None:
        self._market = market
        self._now = now or (lambda: datetime.now(UTC))

    async def minute_bars(
        self, tenant_id: TenantId, symbol: str, since: datetime
    ) -> tuple[PriceBar, ...]:
        start = since if since.tzinfo else since.replace(tzinfo=UTC)
        age_days = (self._now() - start).days + 1  # type: ignore[operator]
        days = max(1, min(CandleInterval.M1.max_days, age_days + 1))
        series = await self._market.history(
            HistoryQuery(
                tenant_id=tenant_id,
                instrument=InstrumentSymbol.parse(symbol),
                interval=CandleInterval.M1,
                days=days,
            )
        )
        if series.provenance.source is DataSource.MOCK:
            return ()
        return tuple(
            PriceBar(at=c.opened_at, high=float(c.high), low=float(c.low), close=float(c.close))
            for c in series.candles
            if c.opened_at >= start
        )
