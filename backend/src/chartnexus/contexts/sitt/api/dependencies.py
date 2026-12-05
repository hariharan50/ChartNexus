"""Per-request assembly for the SITT routes. The context's one edge outward."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from chartnexus.infrastructure.sitt.build_sitt import SittServices, build_sitt
from chartnexus.infrastructure.transport.http.dependencies import get_container


def build_services(request: Request) -> SittServices:
    """One set per app, so the snapshot cache is shared by every request."""
    state = request.app.state
    services: SittServices | None = getattr(state, "sitt_services", None)
    if services is None:
        services = build_sitt(get_container(request))
        state.sitt_services = services
    return services


Services = Annotated[SittServices, Depends(build_services)]
