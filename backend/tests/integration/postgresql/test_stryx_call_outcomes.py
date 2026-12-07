"""STRYX journal against real Postgres: levels stored, pending, outcomes, track record."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest

from chartnexus.bootstrap.settings import DatabaseSettings
from chartnexus.contexts.stryx.domain import call_template, grading
from chartnexus.contexts.stryx.domain.grading import Levels, Outcome
from chartnexus.infrastructure.persistence.postgresql.repositories.stryx.call_repository import (
    SqlAlchemyStryxCallRepository,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database
from chartnexus.shared_kernel.types.identifiers import TenantId

pytestmark = pytest.mark.integration

ASYNC_DSN = "postgresql+asyncpg://chartnexus:chartnexus@localhost:5433/chartnexus"

_LIVE = (
    "[STRYX CALL]\nInstrument: NIFTY 25750 CE\nEntry Style: Breakout\nScore: 7.5/10\n"
    "Entry: 25,740 - 25,750\nSL: 25,700\nTarget 1: 25,800\nTarget 2: 25,850\n"
    "Confidence: High\nReasoning: test.\nStatus: LIVE"
)


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    db = Database.create(DatabaseSettings(url=ASYNC_DSN), use_pool=False)  # type: ignore[arg-type]
    yield db
    await db.dispose()


async def test_levels_pending_outcome_and_track_record(database: Database) -> None:
    repo = SqlAlchemyStryxCallRepository(database)
    tenant = TenantId(uuid.uuid4())
    call = call_template.parse(_LIVE)
    levels = Levels("long", 25740, 25750, 25700, 25800, 25850)

    await repo.append(
        tenant,
        call,
        question="scan",
        raw_answer=_LIVE,
        source="live",
        symbol="NIFTY",
        levels=levels,
        score=7.5,
    )
    # A WATCHING call has no levels and is never graded.
    await repo.append(
        tenant,
        call_template.parse(_LIVE.replace("Status: LIVE", "Status: WATCHING")),
        question="scan",
        raw_answer="x",
        source="live",
    )

    pending = await repo.pending(tenant, days=7)
    assert len(pending) == 1
    assert pending[0].symbol == "NIFTY"
    assert pending[0].levels == levels

    # A provisional outcome is stored but the call stays pending.
    await repo.record_outcome(pending[0].id, Outcome("target1", 55.0, 60.0, -3.0, final=False))
    assert len(await repo.pending(tenant, days=7)) == 1
    assert await repo.graded(tenant, days=30) == ()

    await repo.record_outcome(pending[0].id, Outcome("target2", 105.0, 115.0, -3.0, final=True))
    assert await repo.pending(tenant, days=7) == ()
    assert await repo.graded(tenant, days=30) == (("Breakout", "target2", 105.0),)

    today = await repo.today(tenant)
    live = next(e for e in today if e.status == "LIVE")
    assert (live.direction, live.score, live.outcome, live.outcome_points) == (
        "long",
        7.5,
        "target2",
        105.0,
    )
    records = grading.track_record(await repo.graded(tenant, days=30))
    assert records[0].style == "Breakout" and records[0].wins == 1
