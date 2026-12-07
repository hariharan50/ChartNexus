"""Per-request assembly for STRYX.

Wires the LangGraph agent over the tenant's market-data and options-analytics
services, the Redis session store, and the Postgres trade journal. All the
framework-specific pieces (LangGraph, the chat model, the cross-context bridges)
live in infrastructure, so this module never imports another context's internals
beyond their per-request service builders.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from chartnexus.contexts.stryx.application.ports import SessionStorePort, TradeJournalPort
from chartnexus.contexts.stryx.application.stryx_service import StryxService
from chartnexus.infrastructure.agent.langgraph.build_stryx import (
    build_stryx_agent,
    build_stryx_price_bars,
    has_live_market_data,
)
from chartnexus.infrastructure.persistence.postgresql.repositories.stryx.call_repository import (
    SqlAlchemyStryxCallRepository,
)
from chartnexus.infrastructure.stryx.redis_session_store import StryxRedisSessionStore
from chartnexus.infrastructure.transport.http.dependencies import (
    CurrentPrincipal,
    get_container,
    get_session,
)


@dataclass(slots=True)
class StryxServices:
    agent: StryxService
    sessions: SessionStorePort
    journal: TradeJournalPort
    #: False when the tenant's broker isn't live: market reads would be simulated.
    live_data: bool


async def build_stryx_services(
    request: Request,
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> StryxServices:
    container = get_container(request)
    agent = await build_stryx_agent(request, session, principal.user_id)
    # The journal manages its own sessions: it is written from the streaming
    # response body, after this request's session has finished its unit of work.
    journal = SqlAlchemyStryxCallRepository(container.database)
    sessions = StryxRedisSessionStore(container.redis, principal.tenant_id)
    return StryxServices(
        agent=StryxService(
            agent=agent, journal=journal, price_bars=build_stryx_price_bars(request, session)
        ),
        sessions=sessions,
        journal=journal,
        live_data=await has_live_market_data(request, session, principal.tenant_id),
    )


Services = Annotated[StryxServices, Depends(build_stryx_services)]
