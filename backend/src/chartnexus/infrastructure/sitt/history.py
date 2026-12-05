"""1-minute index history from Kite (``sitt.MinuteBarSource``).

Through ``find_market_feed()`` like every SITT market read. The backfill is
Kite only: it needs the date-range historical call
(``KiteMarketDataProvider.get_history_range``); a FYERS or mock feed is
reported as unavailable rather than half-filling five years of bars.
Read-only: the historical endpoint, nothing else.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import CandleInterval, DataSource
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.intraday import MinuteBar
from chartnexus.infrastructure.sitt.options.chain_feed import market_provider
from chartnexus.shared_kernel.domain.errors import UpstreamError

#: Kite serves at most 60 days of minute candles per request.
_SPAN_DAYS = 60


class KiteMinuteHistory:
    def __init__(self, container: Any) -> None:
        self._container = container

    @property
    def max_span_days(self) -> int:
        return _SPAN_DAYS

    async def history(self, underlying: str, start: datetime, end: datetime) -> list[MinuteBar]:
        async with self._container.database.session() as session:
            provider = await market_provider(self._container, session)
            ranged = getattr(provider, "get_history_range", None)
            if ranged is None:
                raise SourceUnavailableError(
                    "1-minute backfill needs a Kite connection (the feed is not Kite)"
                )
            try:
                series = await ranged(
                    InstrumentSymbol.parse(underlying), CandleInterval.M1, start=start, end=end
                )
            except UpstreamError as exc:
                raise SourceUnavailableError(f"Kite history: {type(exc).__name__}") from None
        if series.provenance.source is DataSource.MOCK:
            raise SourceUnavailableError("Kite history answered with simulated data")
        return [
            MinuteBar(
                ts=candle.opened_at,
                open=float(candle.open),
                high=float(candle.high),
                low=float(candle.low),
                close=float(candle.close),
            )
            for candle in series.candles
        ]
