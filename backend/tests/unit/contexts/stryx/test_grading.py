"""Grading STRYX calls against the bars that followed, and the per-style record."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from chartnexus.contexts.stryx.domain import grading
from chartnexus.contexts.stryx.domain.grading import Levels, PriceBar

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)  # 10:30 IST
DURING = T0 + timedelta(hours=1)
AFTER_CLOSE = datetime(2026, 12, 7, 10, 30, tzinfo=UTC)  # 16:00 IST

LONG = Levels("long", 25740, 25750, 25700, 25800, 25850)
SHORT = Levels("short", 25740, 25750, 25790, 25690, 25640)


def _bars(*ranges: tuple[float, float]) -> list[PriceBar]:
    return [
        PriceBar(at=T0 + timedelta(minutes=i), high=h, low=lo, close=(h + lo) / 2)
        for i, (h, lo) in enumerate(ranges)
    ]


def test_numbers_and_levels_parse() -> None:
    assert grading.numbers("25,735 - 25,750 (on a break)") == [25735.0, 25750.0]
    lv = grading.levels("long", "25,735 - 25,750", "25,700", "25,800", None)
    assert lv is not None and lv.fill == pytest.approx(25742.5) and lv.target2 is None
    # A stop on the wrong side (premiums, a typo) is not graded.
    assert grading.levels("long", "95", "120", "140", None) is None
    assert grading.levels(None, "25,740", "25,700", None, None) is None


def test_long_target2() -> None:
    out = grading.grade(LONG, _bars((25760, 25745), (25810, 25760), (25860, 25800)), now=DURING)
    assert out.result == "target2"
    assert out.points == pytest.approx(105)
    assert out.final is True
    assert out.mfe == pytest.approx(115)


def test_short_stop() -> None:
    out = grading.grade(SHORT, _bars((25750, 25742), (25795, 25750)), now=DURING)
    assert out.result == "stop"
    assert out.points == pytest.approx(-45)


def test_stop_and_target_in_one_bar_counts_as_stop() -> None:
    out = grading.grade(LONG, _bars((25750, 25742), (25810, 25690)), now=DURING)
    assert out.result == "stop"


def test_target1_then_stop_is_a_target1_win() -> None:
    out = grading.grade(LONG, _bars((25750, 25742), (25805, 25760), (25760, 25690)), now=DURING)
    assert out.result == "target1"
    assert out.points == pytest.approx(55)  # fill at the zone mid, 25,745


def test_target1_stays_provisional_until_the_close() -> None:
    bars = _bars((25750, 25742), (25805, 25760))
    assert grading.grade(LONG, bars, now=DURING).final is False
    assert grading.grade(LONG, bars, now=AFTER_CLOSE).final is True


def test_not_triggered_and_expired() -> None:
    never = grading.grade(LONG, _bars((25790, 25760), (25795, 25770)), now=AFTER_CLOSE)
    assert never.result == "not_triggered" and never.points is None and never.final

    flat = grading.grade(LONG, _bars((25750, 25742), (25760, 25730)), now=AFTER_CLOSE)
    assert flat.result == "expired"
    assert flat.points == pytest.approx(0)  # last close 25,745 = the fill
    assert grading.grade(LONG, _bars((25750, 25742)), now=DURING).final is False


def test_track_record_and_weak_styles() -> None:
    rows = [("Breakout", "target1", 50.0)] * 7 + [("Breakout", "stop", -30.0)] * 3
    rows += [("Early", "stop", -40.0)] * 8 + [("Early", "target2", 90.0)] * 2
    rows += [("Momentum", "not_triggered", None)] * 5
    records = {r.style: r for r in grading.track_record(rows)}
    assert records["Breakout"].win_rate == pytest.approx(0.7)
    assert records["Breakout"].avg_points == pytest.approx(26)
    assert not records["Breakout"].weak
    assert records["Early"].weak
    # Calls that never triggered say nothing about a style's accuracy.
    assert "Momentum" not in records

    text = grading.describe(tuple(records.values()), 30)
    assert "20 triggered LIVE calls, 9 won" in text
    assert "Early: 2/10 won (20%)" in text and "WEAK" in text
    assert grading.describe((), 30) == ""


# -- the template, the gate tail and the persona -------------------------------

from chartnexus.contexts.stryx.domain import call_template, confluence, persona  # noqa: E402
from chartnexus.infrastructure.agent.langgraph.stryx_agent import _gate_tail  # noqa: E402

_CALL = (
    "[STRYX CALL]\nInstrument: NIFTY 25750 PE\nDirection: SHORT (PE)\nEntry Style: Breakout\n"
    "Score: 7.5/10\nEntry: 25,740 - 25,750\nSL: 25,790\nTarget 1: 25,690\n"
    "Premium Entry: 95\nPremium SL: 72\nPremium Target: 125\nConfidence: High\n"
    "Reasoning: puts unwinding.\nStatus: LIVE"
)


def test_template_reads_the_new_fields() -> None:
    call = call_template.parse(_CALL)
    assert call.status is call_template.Status.LIVE
    assert call.direction == "SHORT (PE)"
    assert call.score == "7.5/10"
    assert (call.entry, call.premium_entry, call.premium_stop, call.premium_target) == (
        "25,740 - 25,750",
        "95",
        "72",
        "125",
    )


def test_gate_tail_downgrades_and_the_last_status_wins() -> None:
    state = confluence.ScanState(scores={"long": 8.0, "short": 5.5}, time_ok=True)
    tail = _gate_tail(_CALL, state, frozenset(), None)
    assert "confluence 5.5/10 for PE (short) is below 7" in tail
    assert call_template.parse(_CALL + tail).status is call_template.Status.WATCHING

    strong = confluence.ScanState(scores={"long": 3.0, "short": 7.5}, time_ok=True)
    assert _gate_tail(_CALL, strong, frozenset(), None) == ""
    assert "after 15:00" in _gate_tail(_CALL, strong, frozenset(), "after 15:00 IST")
    no_trade = _CALL.replace("Status: LIVE", "Status: NO TRADE")
    assert _gate_tail(no_trade, confluence.ScanState(), frozenset(), None) == ""


def test_persona_scan_method_record_and_direct_mode() -> None:
    text = persona.compose_system(cap_reached=False, track_record="Breakout: 7/10 won")
    assert "get_setup_scan" in text and "Breakout: 7/10 won" in text
    assert "paper-trade calls only" in text

    blocked = persona.compose_system(cap_reached=False, live_blocked="after 15:00 IST")
    assert "no new LIVE call is allowed right now (after 15:00 IST)" in blocked

    direct = persona.compose_system(cap_reached=False, direct_signals=True)
    assert "Direct-signal mode is on" in direct
    assert "paper-trade calls only" not in direct
