"""NSE institutional flows for SITT through the market-breadth adapter.

``NseInstitutionalFlowSource`` already knows NSE's four publications (cash
API, participant OI CSV, FII stats workbook, market activity report), their
headers and their "unpublished day under a 200" quirks. SITT reuses it with a
fallback that answers nothing, because its usual fallback is a simulator.

Flows are market-wide; the breadth port takes a tenant id only to pass to its
fallback, so a fixed nil id is used.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from chartnexus.contexts.market_breadth.domain.constituents import IndexSnapshot
from chartnexus.contexts.market_breadth.domain.flows import (
    FlowDay as BreadthFlowDay,
    Participant,
    Segment,
)
from chartnexus.contexts.market_breadth.domain.open_interest import (
    FutureLegs,
    OiRow,
    OptionLegs,
)
from chartnexus.contexts.sitt.domain.flows import FlowDay
from chartnexus.infrastructure.breadth.nse.flow_source import NseInstitutionalFlowSource
from chartnexus.shared_kernel.types.identifiers import TenantId

_MARKET = TenantId(UUID(int=0))
#: Cash sessions read per refresh (the adapter's own journal).
_CASH_SESSIONS = 30


class _Nothing:
    """A breadth flow source that never invents data."""

    @property
    def source(self) -> str:
        return "mock"

    async def read(
        self,
        tenant_id: TenantId,
        *,
        sessions: int,
        until: date | None = None,
    ) -> list[BreadthFlowDay]:
        del tenant_id, sessions, until
        return []

    async def read_open_interest(self, tenant_id: TenantId, session: date) -> list[OiRow]:
        del tenant_id, session
        return []

    async def neighbours(
        self,
        tenant_id: TenantId,
        session: date,
    ) -> tuple[date | None, date | None]:
        del tenant_id, session
        return (None, None)

    async def read_index(
        self,
        tenant_id: TenantId,
        session: date,
        index: str,
    ) -> IndexSnapshot | None:
        del tenant_id, session, index
        return None


class NseFlowSource:
    """Implements ``sitt.FlowSource``."""

    def __init__(self, http: Any, redis: Any) -> None:
        self._source = NseInstitutionalFlowSource(http, redis, fallback=_Nothing())

    async def cash(self) -> list[FlowDay]:
        days = await self._source.read(_MARKET, sessions=_CASH_SESSIONS)
        out: list[FlowDay] = []
        for day in days:
            cash = day.segment(Segment.CASH)
            if cash is None:
                continue
            out.append(
                FlowDay(
                    session=day.session_date,
                    fii_cash=float(cash.fii.net),
                    dii_cash=None if cash.dii is None else float(cash.dii.net),
                )
            )
        return out

    async def positions(self, session: date) -> FlowDay | None:
        rows = await self._source.read_open_interest(_MARKET, session)
        return positions_from(session, rows)


def positions_from(session: date, rows: list[OiRow]) -> FlowDay | None:
    """FII index futures and index options legs, or ``None`` if absent."""
    futures: FutureLegs | None = None
    options: OptionLegs | None = None
    for row in rows:
        if row.participant is not Participant.FII:
            continue
        if row.segment is Segment.INDEX_FUTURES and isinstance(row.legs, FutureLegs):
            futures = row.legs
        elif row.segment is Segment.INDEX_OPTIONS and isinstance(row.legs, OptionLegs):
            options = row.legs
    if futures is None and options is None:
        return None
    return FlowDay(
        session=session,
        fii_fut_long=futures.long if futures else None,
        fii_fut_short=futures.short if futures else None,
        fii_call_long=options.call_long if options else None,
        fii_call_short=options.call_short if options else None,
        fii_put_long=options.put_long if options else None,
        fii_put_short=options.put_short if options else None,
    )
