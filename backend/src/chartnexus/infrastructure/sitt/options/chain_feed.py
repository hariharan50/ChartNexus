"""Live NIFTY / SENSEX option chains for SITT from the market-wide broker feed.

Same route as the ingest worker (``infrastructure/ingestion/chain_source.py``):
``find_market_feed()`` picks any tenant's active, unexpired Kite connection,
else FYERS, and the provider resolver builds its market-data provider. Two
differences, both on purpose:

* **No mock fallback.** A simulated chain is refused here, so SITT can never
  score made-up open interest; the module shows STALE instead.
* **Market data only.** ``get_option_chain`` and ``get_expiries`` are the only
  provider calls. Nothing here touches orders, positions or holdings.

Broker errors are rebuilt as ``SourceUnavailableError`` with the exception's
type name only, so no URL or token reaches a log line.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from chartnexus.contexts.market_data.application.ports import MarketDataProvider
from chartnexus.contexts.market_data.domain.implied_volatility import backfill_implied_volatility
from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import DataSource, OptionChain
from chartnexus.contexts.sitt.domain.chain import ChainLeg, ChainSnap
from chartnexus.contexts.sitt.domain.config import GammaConfig
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.infrastructure.brokers.provider_resolver import build_provider_resolver
from chartnexus.infrastructure.persistence.postgresql.repositories.integration.broker_connection_repository import (
    SqlAlchemyBrokerConnectionRepository,
)
from chartnexus.shared_kernel.domain.errors import UpstreamError
from chartnexus.shared_kernel.types.identifiers import TenantId


class MarketChainFeed:
    """Implements ``sitt.ChainFeed``."""

    def __init__(self, container: Any, *, gamma: GammaConfig) -> None:
        self._container = container
        self._gamma = gamma

    async def expiries(self, underlying: str) -> tuple[date, ...]:
        try:
            async with self._container.database.session() as session:
                provider = await self._provider(session)
                listed = await provider.get_expiries(InstrumentSymbol.parse(underlying))
        except (UpstreamError, SourceUnavailableError):
            return ()
        if listed.provenance.source is DataSource.MOCK:
            return ()
        out: list[date] = []
        for raw in listed.expiries:
            try:
                out.append(date.fromisoformat(raw))
            except ValueError:
                continue
        return tuple(sorted(out))

    async def chain(self, underlying: str, expiry: date | None) -> ChainSnap:
        try:
            async with self._container.database.session() as session:
                provider = await self._provider(session)
                chain = await provider.get_option_chain(
                    InstrumentSymbol.parse(underlying),
                    expiry=expiry.isoformat() if expiry else None,
                )
        except UpstreamError as exc:
            raise SourceUnavailableError(
                f"{underlying}: broker error ({type(exc).__name__})"
            ) from None
        if chain.provenance.source is DataSource.MOCK:
            raise SourceUnavailableError(f"{underlying}: only a simulated chain is available")
        # FYERS quotes no IV; without this every leg's gamma would be zero.
        chain = backfill_implied_volatility(
            chain,
            valuation_time=chain.provenance.fetched_at,
            risk_free_rate=self._container.settings.market.risk_free_rate,
        )
        return to_snap(underlying, chain, keep=self._gamma.store_strikes)

    async def _provider(self, session: Any) -> MarketDataProvider:
        return await market_provider(self._container, session)


async def market_provider(container: Any, session: Any) -> MarketDataProvider:
    """The market feed's provider (``find_market_feed``), or unavailable."""
    connections = SqlAlchemyBrokerConnectionRepository(session, container.token_cipher)
    connection = await connections.find_market_feed()
    if connection is None:
        raise SourceUnavailableError("no live broker connection (connect Kite or FYERS)")
    resolver = build_provider_resolver(container, connections)
    return await resolver.resolve(TenantId(connection.tenant_id))


def to_snap(underlying: str, chain: OptionChain, *, keep: int) -> ChainSnap:
    """The chain as SITT stores it: ``keep`` strikes either side of the money."""
    spot = float(chain.spot_price)
    rows = sorted(chain.strikes, key=lambda row: row.strike)
    if rows and spot > 0:
        centre = min(range(len(rows)), key=lambda i: abs(float(rows[i].strike) - spot))
        rows = rows[max(0, centre - keep) : centre + keep + 1]
    legs: list[ChainLeg] = []
    for row in rows:
        for side, quote in (("CE", row.call), ("PE", row.put)):
            if quote is None:
                continue
            legs.append(
                ChainLeg(
                    strike=float(row.strike),
                    side=side,
                    oi=int(quote.open_interest),
                    oi_change=int(quote.open_interest_change),
                    ltp=_f(quote.last_price),
                    iv=_f(quote.implied_volatility),
                    volume=int(quote.volume),
                )
            )
    return ChainSnap(
        underlying=underlying,
        expiry=date.fromisoformat(chain.expiry),
        captured_at=chain.provenance.fetched_at,
        spot=spot,
        future=_f(chain.future_price),
        lot_size=chain.lot_size,
        source="live",
        role="near",
        legs=tuple(legs),
    )


def _f(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)
