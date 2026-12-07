"""The STRYX use case sequences the discipline around the agent.

Fakes stand in for the LangGraph adapter and the Postgres journal, pinning the
two things the service owns that HELLA's has no equivalent of: it tells the agent
when the daily LIVE-call cap is already reached, and it journals every completed
call (parsed from the answer, with the raw text) after the stream.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from chartnexus.contexts.stryx.application.ports import (
    AgentDone,
    AgentEvent,
    JournalEntry,
    PendingCall,
    StylesConsidered,
    TextDelta,
    Turn,
)
from chartnexus.contexts.stryx.application.stryx_service import StryxService
from chartnexus.contexts.stryx.domain.call_template import StryxCall
from chartnexus.contexts.stryx.domain.grading import Levels, Outcome, PriceBar
from chartnexus.shared_kernel.types.identifiers import TenantId

TENANT = TenantId(uuid.uuid4())
# 10:30 IST on a Monday: inside the trading window.
_OPEN = lambda: datetime(2026, 12, 7, 5, 0, tzinfo=UTC)  # noqa: E731

_LIVE_ANSWER = (
    "[STRYX CALL]\nInstrument: NIFTY 23100 CE\nEntry Style: Breakout\nEntry: 23,050\n"
    "SL: 22,950\nTarget 1: 23,200\nConfidence: High\nReasoning: OI unwind.\nStatus: LIVE"
)


class _FakeAgent:
    def __init__(self, *, answer: str = _LIVE_ANSWER, available: bool = True) -> None:
        self.available = available
        self._answer = answer
        self.seen_cap_reached: bool | None = None
        self.seen_track_record = ""
        self.seen_live_blocked: str | None = None

    async def run(
        self,
        tenant_id: TenantId,
        symbol: str,
        question: str,
        history: list[Turn],
        *,
        cap_reached: bool,
        track_record: str = "",
        weak_styles: frozenset[str] = frozenset(),
        live_blocked: str | None = None,
    ) -> AsyncIterator[AgentEvent]:
        _ = (tenant_id, symbol, question, history, weak_styles)
        self.seen_cap_reached = cap_reached
        self.seen_track_record = track_record
        self.seen_live_blocked = live_blocked
        yield StylesConsidered(titles=("Breakout Entry",))
        yield TextDelta(text=self._answer)
        yield AgentDone(text=self._answer)


class _FakeJournal:
    def __init__(
        self,
        *,
        live_today: int = 0,
        pending: tuple[PendingCall, ...] = (),
        graded: tuple[tuple[str | None, str, float | None], ...] = (),
    ) -> None:
        self._live_today = live_today
        self._pending = pending
        self._graded = graded
        self.appended: list[tuple[StryxCall, str, str]] = []
        self.extras: list[tuple[str | None, Levels | None, float | None]] = []
        self.outcomes: list[tuple[str, Outcome]] = []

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
        _ = (tenant_id, question)
        self.appended.append((call, raw_answer, source))
        self.extras.append((symbol, levels, score))

    async def pending(self, tenant_id: TenantId, *, days: int) -> tuple[PendingCall, ...]:
        _ = (tenant_id, days)
        return self._pending

    async def record_outcome(self, call_id: str, outcome: Outcome) -> None:
        self.outcomes.append((call_id, outcome))

    async def graded(
        self, tenant_id: TenantId, *, days: int
    ) -> tuple[tuple[str | None, str, float | None], ...]:
        _ = (tenant_id, days)
        return self._graded

    async def live_call_count_today(self, tenant_id: TenantId) -> int:
        _ = tenant_id
        return self._live_today

    async def today(self, tenant_id: TenantId) -> tuple[JournalEntry, ...]:
        _ = tenant_id
        return ()


async def _drain(stream: AsyncIterator[AgentEvent]) -> None:
    async for _ in stream:
        pass


async def test_available_reflects_the_agent() -> None:
    assert (
        StryxService(now=_OPEN, agent=_FakeAgent(available=True), journal=_FakeJournal()).available
        is True
    )
    assert (
        StryxService(now=_OPEN, agent=_FakeAgent(available=False), journal=_FakeJournal()).available
        is False
    )


async def test_cap_not_reached_under_limit() -> None:
    agent = _FakeAgent()
    service = StryxService(now=_OPEN, agent=agent, journal=_FakeJournal(live_today=1))
    await _drain(service.stream(TENANT, "NIFTY", "any setup?"))
    assert agent.seen_cap_reached is False


async def test_cap_reached_at_limit() -> None:
    agent = _FakeAgent()
    service = StryxService(now=_OPEN, agent=agent, journal=_FakeJournal(live_today=2))
    await _drain(service.stream(TENANT, "NIFTY", "any setup?"))
    assert agent.seen_cap_reached is True


async def test_journals_the_parsed_call_after_the_stream() -> None:
    journal = _FakeJournal()
    service = StryxService(now=_OPEN, agent=_FakeAgent(), journal=journal)

    await _drain(service.stream(TENANT, "NIFTY", "any setup?"))

    assert len(journal.appended) == 1
    call, raw_answer, source = journal.appended[0]
    assert call.status.value == "LIVE"
    assert call.instrument == "NIFTY 23100 CE"
    assert raw_answer == _LIVE_ANSWER
    assert source == "live"


async def test_mock_source_detected_from_answer() -> None:
    answer = "[STRYX CALL]\nStatus: NO TRADE\nReasoning: data is mock, illustrative only."
    journal = _FakeJournal()
    service = StryxService(now=_OPEN, agent=_FakeAgent(answer=answer), journal=journal)

    await _drain(service.stream(TENANT, "NIFTY", "any setup?"))

    _, _, source = journal.appended[0]
    assert source == "mock"


async def test_collects_stream_into_one_answer() -> None:
    service = StryxService(now=_OPEN, agent=_FakeAgent(), journal=_FakeJournal())
    answer = await service(TENANT, "NIFTY", "any setup?")
    assert answer.text == _LIVE_ANSWER
    assert answer.symbol == "NIFTY"


async def test_conversational_reply_is_not_journaled() -> None:
    # A greeting reply carries no [STRYX CALL] / Status line, so it must not be
    # logged as a NO TRADE nor touch the daily budget.
    chit_chat = "Hey! I'm STRYX — the aggressive half of the desk. Want me to scan NIFTY?"
    journal = _FakeJournal()
    service = StryxService(now=_OPEN, agent=_FakeAgent(answer=chit_chat), journal=journal)

    await _drain(service.stream(TENANT, "NIFTY", "hi, what's your name?"))

    assert journal.appended == []


# -- grading and the track record ----------------------------------------------


class _FakeBars:
    def __init__(self, bars: tuple[PriceBar, ...]) -> None:
        self._bars = bars

    async def minute_bars(
        self, tenant_id: TenantId, symbol: str, since: datetime
    ) -> tuple[PriceBar, ...]:
        _ = (tenant_id, symbol)
        return tuple(b for b in self._bars if b.at >= since)


def _bar(minute: int, high: float, low: float) -> PriceBar:
    at = datetime(2026, 12, 7, 4, 0, tzinfo=UTC) + timedelta(minutes=minute)
    return PriceBar(at=at, high=high, low=low, close=(high + low) / 2)


async def test_journals_levels_symbol_and_score_for_a_live_call() -> None:
    answer = _LIVE_ANSWER.replace("Status: LIVE", "Score: 7.5/10\nStatus: LIVE")
    journal = _FakeJournal()
    service = StryxService(now=_OPEN, agent=_FakeAgent(answer=answer), journal=journal)
    await _drain(service.stream(TENANT, "BANKNIFTY", "scan"))
    symbol, levels, score = journal.extras[0]
    assert symbol == "NIFTY"
    assert levels is not None and levels.direction == "long" and levels.stop == 22950
    assert score == 7.5


async def test_grades_pending_calls_and_hands_the_agent_its_record() -> None:
    call = PendingCall(
        id="c1",
        created_at=datetime(2026, 12, 7, 4, 0, tzinfo=UTC),
        symbol="NIFTY",
        levels=Levels("long", 23040, 23050, 22950, 23200, None),
    )
    journal = _FakeJournal(
        pending=(call,),
        graded=tuple(("Breakout", "target1", 60.0) for _ in range(6))
        + tuple(("Early", "stop", -40.0) for _ in range(10)),
    )
    bars = _FakeBars((_bar(1, 23060, 23030), _bar(2, 23210, 23100)))
    agent = _FakeAgent()
    service = StryxService(now=_OPEN, agent=agent, journal=journal, price_bars=bars)
    await _drain(service.stream(TENANT, "NIFTY", "scan"))

    assert journal.outcomes[0][0] == "c1"
    assert journal.outcomes[0][1].result == "target1"
    assert "Breakout: 6/6 won" in agent.seen_track_record
    assert "Early: 0/10 won" in agent.seen_track_record and "WEAK" in agent.seen_track_record


async def test_outside_the_window_the_agent_is_told_no_live_call() -> None:
    agent = _FakeAgent()
    late = lambda: datetime(2026, 12, 7, 10, 0, tzinfo=UTC)  # noqa: E731 - 15:30 IST
    service = StryxService(now=late, agent=agent, journal=_FakeJournal())
    await _drain(service.stream(TENANT, "NIFTY", "scan"))
    assert agent.seen_live_blocked is not None and "15:00" in agent.seen_live_blocked
