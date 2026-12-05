"""Pre-open equilibrium quotes from the market feed (``sitt.PreOpenSource``).

Between 09:00 and 09:08 IST the broker's last price is the pre-open
equilibrium. A symbol the broker refuses is skipped; a mock answer is never
used. Quotes are read one at a time: there are about a dozen.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import DataSource
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.infrastructure.observability.structured_logging import get_logger
from chartnexus.infrastructure.sitt.options.chain_feed import market_provider
from chartnexus.shared_kernel.domain.errors import UpstreamError

log = get_logger(__name__)


class MarketPreOpenSource:
    def __init__(self, container: Any) -> None:
        self._container = container

    async def quotes(self, symbols: Sequence[str]) -> dict[str, tuple[float, float]]:
        out: dict[str, tuple[float, float]] = {}
        try:
            async with self._container.database.session() as session:
                provider = await market_provider(self._container, session)
                for symbol in symbols:
                    try:
                        quote = await provider.get_quote(InstrumentSymbol.parse(symbol))
                    except UpstreamError as exc:
                        log.info(
                            "sitt_preopen_quote_skipped", symbol=symbol, error=type(exc).__name__
                        )
                        continue
                    if quote.provenance.source is DataSource.MOCK or quote.previous_close is None:
                        continue
                    out[symbol] = (float(quote.price), float(quote.previous_close))
        except SourceUnavailableError:
            return {}
        return out
