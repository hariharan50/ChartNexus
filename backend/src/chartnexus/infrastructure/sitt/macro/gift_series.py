"""GIFT Nifty for SITT: the NSE IX market watch, live only.

Reuses the global-markets adapter, but with a fallback that answers nothing:
that adapter's own fallback is a simulator, and a simulated GIFT price must
never reach the Gap Engine.
"""

from __future__ import annotations

from typing import Any

from chartnexus.contexts.global_markets.domain.quotes import DataSource, GlobalQuote
from chartnexus.contexts.sitt.domain.config import IndicatorSpec
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.readings import Point, Series
from chartnexus.infrastructure.global_markets.nseix.gift_source import NseIxGiftNiftySource
from chartnexus.infrastructure.global_markets.nseix.settlement_source import NseIxSettlements

KEY = "GIFT"


class _NoGift:
    """The fallback: no answer rather than a made-up one."""

    @property
    def name(self) -> str:
        return "none"

    async def get_quote(self, nifty_spot: GlobalQuote | None) -> GlobalQuote | None:  # noqa: ARG002
        return None


class GiftSeriesSource:
    """Implements ``sitt.MacroSeriesSource`` for the ``GIFT`` key only."""

    def __init__(self, http: Any, redis: Any) -> None:
        self._source = NseIxGiftNiftySource(
            http,
            redis,
            fallback=_NoGift(),
            settlements=NseIxSettlements(http, redis),
        )

    @property
    def name(self) -> str:
        return "nseix"

    def supports(self, spec: IndicatorSpec) -> bool:
        return spec.key == KEY

    async def series(self, spec: IndicatorSpec) -> Series:  # noqa: ARG002
        quote = await self._source.get_quote(None)
        if quote is None or quote.provenance is None:
            raise SourceUnavailableError("GIFT: NSE IX did not answer")
        if quote.provenance.source is not DataSource.LIVE:
            raise SourceUnavailableError("GIFT: only a simulated price is available")
        point = Point(at=quote.provenance.fetched_at, value=float(quote.price))
        return Series(points=(point,), source=self.name)
