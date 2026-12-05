"""Whether a tenant's market data is live: the gate for Hella and STRYX.

With no broker connected, or a Kite login past its 06:00 IST logout, market
reads fall back to the simulated (mock) feed. That is fine for a chart labelled
"simulated", but an agent turns those prices into levels and calls that look
real, so both agents refuse to answer until the tenant's own broker is live.

Shared by ``build.py`` (Hella), ``build_stryx.py`` (STRYX), ``build_hugin.py`` and
``build_mme100.py``, whose background loops also skip a tenant that isn't live. Imports of the
broker and persistence layers are deferred, as in those builders, so the
contexts' dependencies that import a builder gain no static edge through here.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from chartnexus.shared_kernel.types.identifiers import TenantId


async def has_live_market_data(
    request: Request, session: AsyncSession, tenant_id: TenantId
) -> bool:
    """True when the tenant has an active, connected, unexpired broker connection."""
    return await has_live_market_data_from(request.app.state.container, session, tenant_id)


async def has_live_market_data_from(
    container: Any, session: AsyncSession, tenant_id: TenantId
) -> bool:
    """The same check from a ``Container``, for background workers (HUGIN, MME100)."""
    from chartnexus.infrastructure.brokers.provider_resolver import (  # noqa: PLC0415
        build_provider_resolver,
    )
    from chartnexus.infrastructure.persistence.postgresql.repositories.integration.broker_connection_repository import (  # noqa: PLC0415
        SqlAlchemyBrokerConnectionRepository,
    )

    resolver = build_provider_resolver(
        container, SqlAlchemyBrokerConnectionRepository(session, container.token_cipher)
    )
    return await resolver.is_live(tenant_id)
