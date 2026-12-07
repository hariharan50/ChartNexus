"""The STRYX use case: hunt a setup, stream the call, and journal it.

Thin, but it owns the discipline that HELLA has no equivalent of:

1. *Before* the agent runs, it counts today's LIVE calls in the journal and, if
   the cap is already hit, tells the agent to answer NO TRADE / WATCHING only —
   the cap is enforced from the durable journal, never trusted to the model.
2. *After* the stream completes, it parses the answer into a structured call and
   appends it to the journal (every status, including NO TRADE), so STRYX's
   hit-rate can be backtested as its own metric later.

The agent loop, tools and model live behind ``AgentPort``; this use case only
sequences the discipline around it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from chartnexus.contexts.stryx.application.ports import (
    AgentDone,
    AgentEvent,
    AgentPort,
    PriceBarsPort,
    TextDelta,
    TradeJournalPort,
    Turn,
)
from chartnexus.contexts.stryx.domain import call_template, confluence, discipline, grading
from chartnexus.shared_kernel.types.identifiers import TenantId


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    symbol: str


def _source_of(answer: str) -> str:
    """Best-effort provenance for the journal: STRYX names mock data in its read."""
    lowered = answer.lower()
    return "mock" if ("mock" in lowered or "simulated" in lowered) else "live"


_IST = timezone(timedelta(hours=5, minutes=30))
#: How far back ungraded calls are picked up, and the track record's window.
GRADE_LOOKBACK_DAYS = 7
TRACK_RECORD_DAYS = 30
#: Grading reads the broker; it must never hold up a scan for long.
GRADE_TIMEOUT_SECONDS = 8.0


def _direction(call: call_template.StryxCall) -> str | None:
    direction = confluence.direction_of(call.instrument)
    if direction is None and call.direction:
        upper = call.direction.upper()
        direction = "long" if "LONG" in upper else "short" if "SHORT" in upper else None
    return direction


def _levels_of(call: call_template.StryxCall) -> grading.Levels | None:
    if call.status is not call_template.Status.LIVE:
        return None
    return grading.levels(_direction(call), call.entry, call.stop, call.target1, call.target2)


def _symbol_of(instrument: str | None, fallback: str) -> str:
    """The index a call trades: the instrument's first word ("BANKNIFTY 52000 CE")."""
    first = (instrument or "").strip().split(" ")[0].upper()
    return first if first.isalpha() else fallback.upper()


def _score_of(text: str | None) -> float | None:
    found = grading.numbers(text)
    return found[0] if found and found[0] <= confluence.MAX_SCORE else None


class StryxService:
    def __init__(
        self,
        *,
        agent: AgentPort,
        journal: TradeJournalPort,
        price_bars: PriceBarsPort | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._agent = agent
        self._journal = journal
        self._bars = price_bars
        self._now = now or (lambda: datetime.now(UTC))

    async def grade_pending(self, tenant_id: TenantId) -> int:
        """Grade this tenant's LIVE calls whose outcome isn't final. Returns how many."""
        if self._bars is None:
            return 0
        now = self._now()
        done = 0
        for call in await self._journal.pending(tenant_id, days=GRADE_LOOKBACK_DAYS):
            bars = await self._bars.minute_bars(tenant_id, call.symbol, call.created_at)
            day = call.created_at.astimezone(_IST).date()
            session = [b for b in bars if b.at.astimezone(_IST).date() == day]
            outcome = grading.grade(call.levels, session, now=now)
            await self._journal.record_outcome(call.id, outcome)
            done += 1
        return done

    async def track_record(self, tenant_id: TenantId) -> tuple[grading.StyleRecord, ...]:
        rows = await self._journal.graded(tenant_id, days=TRACK_RECORD_DAYS)
        return grading.track_record(rows)

    @property
    def available(self) -> bool:
        return self._agent.available

    async def stream(
        self,
        tenant_id: TenantId,
        symbol: str,
        question: str,
        history: list[Turn] | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Stream STRYX's call, enforcing the cap up front and journaling at the end."""
        try:
            live_today = await self._journal.live_call_count_today(tenant_id)
        except Exception:  # a journal read must not block the call
            live_today = 0
        cap_reached = live_today >= discipline.MAX_LIVE_CALLS_PER_DAY

        # Learn before hunting: grade what earlier calls did, then hand STRYX its
        # record. Neither may block or fail the scan.
        records: tuple[grading.StyleRecord, ...] = ()
        with suppress(Exception):
            await asyncio.wait_for(self.grade_pending(tenant_id), GRADE_TIMEOUT_SECONDS)
        with suppress(Exception):
            records = await self.track_record(tenant_id)
        weak = frozenset(r.style.lower() for r in records if r.weak)
        window = confluence.time_verdict(self._now(), expiry=None)

        parts: list[str] = []
        final = ""
        async for event in self._agent.run(
            tenant_id,
            symbol,
            question,
            history or [],
            cap_reached=cap_reached,
            track_record=grading.describe(records, TRACK_RECORD_DAYS),
            weak_styles=weak,
            live_blocked=None if window.live_allowed else window.reason,
        ):
            if isinstance(event, AgentDone):
                final = event.text
            elif isinstance(event, TextDelta):
                parts.append(event.text)
            yield event

        # Prefer the adapter's assembled final text; fall back to the streamed
        # deltas if it never sent a done event.
        answer = (final or "".join(parts)).strip()
        # Only journal actual calls — a friendly "hi, I'm STRYX" reply is not a
        # NO TRADE and must not fill the journal or touch the daily budget.
        if answer and call_template.is_call(answer):
            call = call_template.parse(answer)
            # A journal write failing is a discipline problem, not a reason to
            # throw away the answer the user is already reading.
            with suppress(Exception):
                await self._journal.append(
                    tenant_id,
                    call,
                    question=question,
                    raw_answer=answer,
                    source=_source_of(answer),
                    symbol=_symbol_of(call.instrument, symbol),
                    levels=_levels_of(call),
                    score=_score_of(call.score),
                )

    async def __call__(self, tenant_id: TenantId, symbol: str, question: str) -> Answer:
        """Collect the stream into one :class:`Answer` (non-streaming callers)."""
        parts: list[str] = []
        final = ""
        async for event in self.stream(tenant_id, symbol, question):
            if isinstance(event, AgentDone):
                final = event.text
            elif isinstance(event, TextDelta):
                parts.append(event.text)
        return Answer(text=(final or "".join(parts)).strip(), symbol=symbol)
