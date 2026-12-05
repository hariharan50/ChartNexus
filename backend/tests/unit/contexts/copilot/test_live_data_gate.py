"""Hella and STRYX refuse to answer on simulated prices.

With no live broker (none connected, or a Kite login past 06:00 IST), market
reads fall back to the mock feed. Both agents then answer with a "connect your
broker" message instead of levels or calls built on fake numbers, and the agent
itself is never called (no LLM spend). Asserted on the HTTP bytes a client gets.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from chartnexus.contexts.copilot.api import router as copilot_router
from chartnexus.contexts.copilot.api.dependencies import CopilotServices, build_copilot_services
from chartnexus.contexts.stryx.api import router as stryx_router
from chartnexus.contexts.stryx.api.dependencies import StryxServices, build_stryx_services
from chartnexus.infrastructure.transport.http.dependencies import Principal, get_principal
from chartnexus.shared_kernel.types.identifiers import TenantId, UserId

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Claims:
    subject: UserId
    tenant_id: TenantId


class _Agent:
    """Available, but must never be asked: a not-live turn stops before it."""

    available = True

    def stream(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the agent ran on simulated data")

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the agent ran on simulated data")


def _client(router: Any, dependency: Any, services: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router.router, prefix="/api/v1")
    app.dependency_overrides[dependency] = lambda: services
    app.dependency_overrides[get_principal] = lambda: Principal(
        claims=_Claims(  # type: ignore[arg-type]
            subject=UserId(uuid.uuid4()), tenant_id=TenantId(uuid.uuid4())
        )
    )
    return TestClient(app)


def _copilot(*, live: bool) -> TestClient:
    services = CopilotServices(agent=_Agent(), sessions=object(), live_data=live)  # type: ignore[arg-type]
    return _client(copilot_router, build_copilot_services, services)


def _stryx(*, live: bool) -> TestClient:
    services = StryxServices(
        agent=_Agent(),  # type: ignore[arg-type]
        sessions=object(),  # type: ignore[arg-type]
        journal=object(),  # type: ignore[arg-type]
        live_data=live,
    )
    return _client(stryx_router, build_stryx_services, services)


@pytest.mark.parametrize(("make", "agent"), [(_copilot, "copilot"), (_stryx, "stryx")])
class TestNotLive:
    def test_availability_reports_live_data(self, make: Any, agent: str) -> None:
        body = make(live=False).get(f"/api/v1/{agent}/availability").json()
        assert body == {"available": True, "live_data": False}

    def test_stream_says_connect_your_broker_and_stops(self, make: Any, agent: str) -> None:
        response = make(live=False).post(
            f"/api/v1/{agent}/NIFTY/ask/stream", json={"question": "Give me a trade idea"}
        )
        frames = [
            json.loads(line.removeprefix("data: "))
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        assert len(frames) == 1
        assert frames[0]["type"] == "error"
        assert "Settings → Broker" in frames[0]["message"]

    def test_ask_is_a_conflict(self, make: Any, agent: str) -> None:
        response = make(live=False).post(f"/api/v1/{agent}/NIFTY/ask", json={"question": "hi"})
        assert response.status_code == 409
        assert "No live market data" in response.json()["detail"]


def test_availability_live_when_the_broker_is_live() -> None:
    body = _copilot(live=True).get("/api/v1/copilot/availability").json()
    assert body == {"available": True, "live_data": True}


# -- MME100 and HUGIN ----------------------------------------------------------


def _mme100(*, live: bool) -> TestClient:
    from chartnexus.contexts.mme100.api import router as mme100_router  # noqa: PLC0415
    from chartnexus.contexts.mme100.api.dependencies import (  # noqa: PLC0415
        Mme100Services,
        build_services,
    )

    services = Mme100Services(
        agent=_Agent(),  # type: ignore[arg-type]
        sessions=object(),  # type: ignore[arg-type]
        briefing=object(),  # type: ignore[arg-type]
        get_enrollment=object(),  # type: ignore[arg-type]
        set_enrollment=object(),  # type: ignore[arg-type]
        live_data=live,
    )
    return _client(mme100_router, build_services, services)


class TestMme100NotLive:
    def test_availability(self) -> None:
        body = _mme100(live=False).get("/api/v1/mme100/availability").json()
        assert body == {"available": True, "live_data": False}

    def test_stream_says_connect_your_broker(self) -> None:
        text = (
            _mme100(live=False)
            .post("/api/v1/mme100/NIFTY/ask/stream", json={"question": "Pre-market read"})
            .text
        )
        assert '"type": "error"' in text
        assert "Settings → Broker" in text

    def test_ask_is_a_conflict(self) -> None:
        response = _mme100(live=False).post("/api/v1/mme100/NIFTY/ask", json={"question": "hi"})
        assert response.status_code == 409


def _hugin_app(*, live: bool) -> TestClient:
    from chartnexus.contexts.hugin.api import router as hugin_router  # noqa: PLC0415
    from chartnexus.contexts.hugin.api.dependencies import (  # noqa: PLC0415
        build_hugin_calls,
        build_hugin_chat,
        build_hugin_services,
    )
    from chartnexus.infrastructure.hugin.build_hugin import (  # noqa: PLC0415
        HuginCallServices,
        HuginChatServices,
        HuginReadServices,
    )

    client = _client(
        hugin_router,
        build_hugin_services,
        HuginReadServices(
            memory=object(),  # type: ignore[arg-type]
            history=object(),  # type: ignore[arg-type]
            available=True,
            get_enrollment=object(),  # type: ignore[arg-type]
            set_enrollment=object(),  # type: ignore[arg-type]
            live_data=live,
        ),
    )
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[build_hugin_chat] = lambda: HuginChatServices(
        ask=_Agent(),  # type: ignore[arg-type]
        sessions=object(),  # type: ignore[arg-type]
        live_data=live,
    )
    overrides[build_hugin_calls] = lambda: HuginCallServices(
        generate=_Agent(),  # type: ignore[arg-type]
        recent=object(),  # type: ignore[arg-type]
        live_data=live,
    )
    return client


class TestHuginNotLive:
    def test_availability(self) -> None:
        body = _hugin_app(live=False).get("/api/v1/hugin/availability").json()
        assert body == {"available": True, "live_data": False}

    def test_chat_says_connect_your_broker(self) -> None:
        text = (
            _hugin_app(live=False)
            .post("/api/v1/hugin/NIFTY/ask/stream", json={"question": "What did you learn?"})
            .text
        )
        assert '"type": "error"' in text
        assert "Settings → Broker" in text

    def test_no_new_call(self) -> None:
        response = _hugin_app(live=False).post("/api/v1/hugin/NIFTY/call")
        assert response.status_code == 409


async def test_hugin_tick_skips_a_tenant_without_a_live_broker() -> None:
    from datetime import UTC, datetime  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415

    from chartnexus.entrypoints.hugin_runtime import _run_tick  # noqa: PLC0415
    from chartnexus.infrastructure.hugin.build_hugin import HuginCycleServices  # noqa: PLC0415

    live_tenant = SimpleNamespace(tenant_id=TenantId(uuid.uuid4()), owner_user_id="live")
    mock_tenant = SimpleNamespace(tenant_id=TenantId(uuid.uuid4()), owner_user_id="mock")
    reflected: list[str] = []

    class _Directory:
        async def enrolled_tenants(self) -> list[Any]:
            return [live_tenant, mock_tenant]

    async def market_live(tenant_id: TenantId) -> bool:
        return tenant_id == live_tenant.tenant_id

    async def reflector_for(user_id: Any) -> Any:
        reflected.append(user_id)
        return SimpleNamespace(available=False)  # stop before any market read

    services = HuginCycleServices(
        directory=_Directory(),  # type: ignore[arg-type]
        market=object(),  # type: ignore[arg-type]
        store=object(),  # type: ignore[arg-type]
        reflector_for=reflector_for,
        lessons_top_k=3,
        market_live=market_live,
    )
    hugin = SimpleNamespace(max_tenants_per_tick=10, instruments=["NIFTY"], lessons_top_k=3)
    await _run_tick(services, hugin, tick_at=datetime.now(UTC))  # type: ignore[arg-type]

    assert reflected == ["live"]


async def test_mme100_morning_skips_a_tenant_without_a_live_broker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextlib  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415

    from chartnexus.entrypoints import mme100_runtime  # noqa: PLC0415

    live_tenant = SimpleNamespace(tenant_id=TenantId(uuid.uuid4()), owner_user_id="live")
    mock_tenant = SimpleNamespace(tenant_id=TenantId(uuid.uuid4()), owner_user_id="mock")
    built: list[str] = []

    async def is_live(container: Any, session: Any, tenant_id: TenantId) -> bool:
        return tenant_id == live_tenant.tenant_id

    async def build_agent(container: Any, session: Any, user_id: Any) -> Any:
        built.append(user_id)
        return SimpleNamespace(available=False)  # stop before any briefing

    monkeypatch.setattr(mme100_runtime, "tenant_has_live_market_data", is_live)
    monkeypatch.setattr(mme100_runtime, "build_mme100_worker_agent", build_agent)

    class _Directory:
        async def enrolled_tenants(self) -> list[Any]:
            return [live_tenant, mock_tenant]

    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield object()

    container = SimpleNamespace(database=SimpleNamespace(session=session))
    settings = SimpleNamespace(instruments=["NIFTY"], max_tenants_per_tick=10)
    await mme100_runtime._run_tick(
        container,  # type: ignore[arg-type]
        _Directory(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        settings,  # type: ignore[arg-type]
        tick_at=datetime.now(UTC),
    )

    assert built == ["live"]
