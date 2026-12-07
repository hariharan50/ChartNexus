"""The one place STRYX calls are written and read.

Implements the stryx context's ``TradeJournalPort`` over the ``stryx_calls``
table. Two reads matter: ``live_call_count_today`` (the number that enforces the
daily cap) and ``today`` (the day's journal view). Both bound "today" to the IST
trading day, converted to UTC for the timestamp column — the same day boundary
the Redis session store and the frontend use, so the cap resets with the session.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update

from chartnexus.contexts.stryx.application.ports import (
    JournalEntry,
    PendingCall,
    TradeJournalPort,
)
from chartnexus.contexts.stryx.domain.call_template import Status, StryxCall
from chartnexus.contexts.stryx.domain.grading import Levels, Outcome
from chartnexus.infrastructure.persistence.postgresql.models.stryx.stryx_call import (
    StryxCallRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database
from chartnexus.shared_kernel.types.identifiers import TenantId

# India observes no DST, so a fixed +05:30 offset is correct.
_IST = timezone(timedelta(hours=5, minutes=30))


def _ist_day_start_utc(now: datetime | None = None) -> datetime:
    """Midnight IST of the current IST day, expressed in UTC for timestamp filters."""
    now_ist = (now or datetime.now(UTC)).astimezone(_IST)
    midnight_ist = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight_ist.astimezone(UTC)


class SqlAlchemyStryxCallRepository:
    """Writes and reads STRYX calls for one tenant at a time.

    Owns short-lived sessions instead of borrowing the request's. STRYX journals
    from inside a ``StreamingResponse`` body, which runs *after* the request-scoped
    session's unit of work has ended — a row flushed onto that session is never
    committed, so every call was silently dropped and the daily LIVE cap could
    never bite. Each method therefore opens its own session; ``append`` commits.
    """

    def __init__(self, database: Database) -> None:
        self._db = database

    async def append(
        self,
        tenant_id: TenantId,
        call: StryxCall,
        *,
        question: str,
        raw_answer: str,
        source: str,
        symbol: str | None = None,
        levels: Levels | None = None,
        score: float | None = None,
    ) -> None:
        record = StryxCallRecord(
            tenant_id=tenant_id,
            question=question,
            status=call.status.value,
            instrument=call.instrument,
            entry_style=call.entry_style,
            entry=call.entry,
            stop=call.stop,
            target1=call.target1,
            target2=call.target2,
            confidence=call.confidence,
            reasoning=call.reasoning,
            raw_answer=raw_answer,
            source=source if source in ("live", "mock") else "live",
            symbol=symbol,
            direction=levels.direction if levels else None,
            entry_low=_dec(levels.entry_low) if levels else None,
            entry_high=_dec(levels.entry_high) if levels else None,
            stop_level=_dec(levels.stop) if levels else None,
            target1_level=_dec(levels.target1) if levels else None,
            target2_level=_dec(levels.target2) if levels else None,
            score=_dec(score),
        )
        async with self._db.session() as session:
            session.add(record)

    async def pending(self, tenant_id: TenantId, *, days: int) -> tuple[PendingCall, ...]:
        stmt = (
            select(StryxCallRecord)
            .where(
                StryxCallRecord.tenant_id == tenant_id,
                StryxCallRecord.status == Status.LIVE.value,
                StryxCallRecord.graded_at.is_(None),
                StryxCallRecord.symbol.is_not(None),
                StryxCallRecord.stop_level.is_not(None),
                StryxCallRecord.created_at >= _ist_day_start_utc() - timedelta(days=days),
            )
            .order_by(StryxCallRecord.created_at)
        )
        async with self._db.read_session() as session:
            records = (await session.execute(stmt)).scalars().all()
            return tuple(_pending_of(r) for r in records if _gradeable(r))

    async def record_outcome(self, call_id: str, outcome: Outcome) -> None:
        stmt = (
            update(StryxCallRecord)
            .where(StryxCallRecord.id == UUID(call_id))
            .values(
                outcome=outcome.result,
                outcome_points=_dec(outcome.points),
                mfe_points=_dec(outcome.mfe),
                mae_points=_dec(outcome.mae),
                # Only a final outcome stops the call being re-graded.
                graded_at=datetime.now(UTC) if outcome.final else None,
            )
        )
        async with self._db.session() as session:
            await session.execute(stmt)

    async def graded(
        self, tenant_id: TenantId, *, days: int
    ) -> tuple[tuple[str | None, str, float | None], ...]:
        stmt = select(
            StryxCallRecord.entry_style, StryxCallRecord.outcome, StryxCallRecord.outcome_points
        ).where(
            StryxCallRecord.tenant_id == tenant_id,
            StryxCallRecord.status == Status.LIVE.value,
            StryxCallRecord.graded_at.is_not(None),
            StryxCallRecord.outcome.is_not(None),
            StryxCallRecord.created_at >= _ist_day_start_utc() - timedelta(days=days),
        )
        async with self._db.read_session() as session:
            rows = (await session.execute(stmt)).all()
        return tuple((style, str(outcome), _flt(points)) for style, outcome, points in rows)

    async def live_call_count_today(self, tenant_id: TenantId) -> int:
        stmt = (
            select(func.count())
            .select_from(StryxCallRecord)
            .where(
                StryxCallRecord.tenant_id == tenant_id,
                StryxCallRecord.status == Status.LIVE.value,
                StryxCallRecord.created_at >= _ist_day_start_utc(),
            )
        )
        async with self._db.read_session() as session:
            return int((await session.execute(stmt)).scalar_one())

    async def today(self, tenant_id: TenantId) -> tuple[JournalEntry, ...]:
        stmt = (
            select(StryxCallRecord)
            .where(
                StryxCallRecord.tenant_id == tenant_id,
                StryxCallRecord.created_at >= _ist_day_start_utc(),
            )
            .order_by(StryxCallRecord.created_at.desc())
        )
        async with self._db.read_session() as session:
            records = (await session.execute(stmt)).scalars().all()
            return tuple(_to_entry(record) for record in records)


def _to_entry(record: StryxCallRecord) -> JournalEntry:
    return JournalEntry(
        created_at=record.created_at,
        instrument=record.instrument,
        entry_style=record.entry_style,
        status=record.status,
        entry=record.entry,
        stop=record.stop,
        target1=record.target1,
        target2=record.target2,
        confidence=record.confidence,
        reasoning=record.reasoning,
        direction=record.direction,
        score=_flt(record.score),
        outcome=record.outcome,
        outcome_points=_flt(record.outcome_points),
    )


def _gradeable(r: StryxCallRecord) -> bool:
    return r.entry_low is not None and r.entry_high is not None and r.stop_level is not None


def _pending_of(r: StryxCallRecord) -> PendingCall:
    return PendingCall(
        id=str(r.id),
        created_at=r.created_at,
        symbol=r.symbol or "",
        levels=Levels(
            direction=r.direction or "long",
            entry_low=float(r.entry_low or 0),
            entry_high=float(r.entry_high or 0),
            stop=float(r.stop_level or 0),
            target1=_flt(r.target1_level),
            target2=_flt(r.target2_level),
        ),
    )


def _dec(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(round(value, 2)))


def _flt(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


# Structural check: the repository satisfies the port.
_: type[TradeJournalPort] = SqlAlchemyStryxCallRepository
