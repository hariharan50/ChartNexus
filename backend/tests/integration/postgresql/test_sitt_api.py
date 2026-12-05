"""SITT is open to every signed-in user; only the manual job route is admin-only.

Uses throwaway accounts. One is made admin by writing the role directly for
the length of one test and is put back to a normal user afterwards, so the dev
database is not left with an extra admin.

Requires the compose stack:  docker compose -f deploy/compose/compose.yml up -d
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from chartnexus.bootstrap.settings import Settings
from chartnexus.contexts.sitt.domain.config import INDICATORS
from chartnexus.entrypoints.main_api import create_app

pytestmark = [pytest.mark.integration, pytest.mark.security]

DSN = "postgresql+asyncpg://chartnexus:chartnexus@localhost:5433/chartnexus"
API = "/api/v1/sitt"
_LOOPS_OFF = {"in_process": False}


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings(
        environment="local",
        database={"url": DSN},
        redis={"url": "redis://localhost:6381/0", "key_prefix": f"it-{uuid.uuid4().hex[:8]}"},
        auth={"jwt_signing_key": "integration-test-signing-key-long-enough"},
        security={"cookie_secure": False},
        market={"ingest_in_process": False},
        trade_buddy={"enabled": False, "in_process": False},
        hugin=_LOOPS_OFF,
        mme100=_LOOPS_OFF,
        report=_LOOPS_OFF,
        catalog=_LOOPS_OFF,
        futures_oi=_LOOPS_OFF,
        futures_history=_LOOPS_OFF,
        sitt={"enabled": False, "in_process": False},
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _sign_up(client: TestClient) -> tuple[str, dict[str, str]]:
    """A fresh normal account: its email and the CSRF header its POSTs need."""
    email = f"sitt-{uuid.uuid4().hex[:12]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "a-perfectly-fine-password",
            "phone": f"9{secrets.randbelow(1_000_000_000):09d}",
        },
    )
    assert response.status_code == 201, response.text
    return email, {"X-CSRF-Token": response.json()["tokens"]["csrf_token"]}


async def _set_roles(email: str, roles: list[str]) -> None:
    engine = create_async_engine(DSN)
    async with engine.begin() as connection:
        await connection.execute(
            sa.text("update users set roles = cast(:roles as varchar[]) where email = :email"),
            {"roles": roles, "email": email},
        )
    await engine.dispose()


def test_signed_out_is_refused(client: TestClient) -> None:
    assert client.get(f"{API}/overview").status_code == 401


def test_any_signed_in_user_gets_the_overview(client: TestClient) -> None:
    _sign_up(client)  # a normal account, no admin role
    response = client.get(f"{API}/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] in {"pre_market", "live", "review"}
    assert [chip["key"] for chip in body["ticker"]] == [
        spec.key for spec in INDICATORS if spec.ticker
    ]
    assert {"kite", "fyers", "yahoo", "fred"} <= {feed["source"] for feed in body["feeds"]}
    assert body["seconds_to_open"] >= 0


def test_any_signed_in_user_gets_a_snapshot(client: TestClient) -> None:
    _sign_up(client)
    response = client.get(f"{API}/snapshot", params={"underlying": "SENSEX"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["underlying"] == "SENSEX"
    assert [m["module"] for m in body["modules"]] == [
        "bias",
        "global",
        "macro",
        "gap",
        "gamma",
        "volatility",
        "structure",
        "daytype",
        "flow",
        "events",
    ]
    assert client.get(f"{API}/snapshot", params={"underlying": "BANKNIFTY"}).status_code == 422


def test_signed_out_gets_no_snapshot(client: TestClient) -> None:
    assert client.get(f"{API}/snapshot").status_code == 401


def test_the_manual_job_route_stays_admin_only(client: TestClient) -> None:
    _, csrf = _sign_up(client)
    # A developer tool that spends outbound requests: not for every user.
    response = client.post(f"{API}/jobs/global_sweep/run", headers=csrf)
    assert response.status_code == 403
    # Refused by the admin check, not by CSRF (both are "forbidden").
    assert "permission" in response.json()["detail"]


async def test_an_admin_unknown_job_is_a_404_and_nothing_runs(client: TestClient) -> None:
    email, csrf = _sign_up(client)
    await _set_roles(email, ["owner", "admin"])
    try:
        assert client.post(f"{API}/jobs/not_a_job/run", headers=csrf).status_code == 404
    finally:
        await _set_roles(email, ["owner"])


def test_sitt_has_no_ai_alert_or_plan_routes(client: TestClient) -> None:
    # Removed on purpose (owner decision 2026-12-05): SITT keeps no per-user data.
    _, csrf = _sign_up(client)
    for path in ("brief", "chat", "alerts", "plan"):
        assert client.get(f"{API}/{path}").status_code == 404, path
    assert client.post(f"{API}/plan/lock", json={}, headers=csrf).status_code in (404, 405)
