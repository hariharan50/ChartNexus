"""SITT's IST clock: modes, the India close, the bell, and the slot table."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest

from chartnexus.contexts.sitt.domain.clock import (
    Mode,
    last_india_close,
    mode_at,
    next_open,
    previous_india_closes,
    session_ahead,
    trade_date_for,
)
from chartnexus.contexts.sitt.domain.config import IST
from chartnexus.contexts.sitt.domain.schedule import Slot, firings_on, next_firing

pytestmark = pytest.mark.unit

NO_HOLIDAYS: frozenset[date] = frozenset()
# 2026-12-04 is a Friday.
FRIDAY = date(2026, 12, 4)
MONDAY = date(2026, 12, 7)


def ist(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=IST)


@pytest.mark.parametrize(
    ("moment", "mode"),
    [
        (ist(FRIDAY, 7, 0), Mode.PRE_MARKET),
        (ist(FRIDAY, 9, 14), Mode.PRE_MARKET),
        (ist(FRIDAY, 9, 15), Mode.LIVE),
        (ist(FRIDAY, 15, 29), Mode.LIVE),
        (ist(FRIDAY, 15, 30), Mode.REVIEW),
        (ist(date(2026, 12, 5), 10, 0), Mode.REVIEW),  # Saturday
    ],
)
def test_mode_follows_the_ist_clock(moment: datetime, mode: Mode) -> None:
    assert mode_at(moment, NO_HOLIDAYS) is mode


def test_mode_reads_utc_input_in_ist() -> None:
    # 03:50 UTC is 09:20 IST.
    assert mode_at(datetime(2026, 12, 4, 3, 50, tzinfo=UTC), NO_HOLIDAYS) is Mode.LIVE


def test_last_india_close_before_and_after_the_close() -> None:
    assert last_india_close(ist(FRIDAY, 10), NO_HOLIDAYS) == ist(date(2026, 12, 3), 15, 30)
    assert last_india_close(ist(FRIDAY, 16), NO_HOLIDAYS) == ist(FRIDAY, 15, 30)
    # Monday morning measures from Friday's close.
    assert last_india_close(ist(MONDAY, 8), NO_HOLIDAYS) == ist(FRIDAY, 15, 30)


def test_a_holiday_is_skipped() -> None:
    holidays = frozenset({date(2026, 12, 3)})
    assert last_india_close(ist(FRIDAY, 10), holidays) == ist(date(2026, 12, 2), 15, 30)
    assert mode_at(ist(date(2026, 12, 3), 10), holidays) is Mode.REVIEW


def test_previous_closes_are_newest_first_and_skip_the_weekend() -> None:
    closes = previous_india_closes(ist(MONDAY, 15, 30), 2, NO_HOLIDAYS)
    assert closes == [ist(FRIDAY, 15, 30), ist(date(2026, 12, 3), 15, 30)]


def test_next_open_and_trade_date() -> None:
    assert next_open(ist(FRIDAY, 8), NO_HOLIDAYS) == ist(FRIDAY, 9, 15)
    assert next_open(ist(FRIDAY, 10), NO_HOLIDAYS) == ist(MONDAY, 9, 15)
    assert trade_date_for(ist(date(2026, 12, 6), 12), NO_HOLIDAYS) == FRIDAY


def test_the_global_sweep_fires_every_15_minutes_from_0630() -> None:
    firings = firings_on(FRIDAY, [Slot.GLOBAL_SWEEP])
    assert firings[0].at == ist(FRIDAY, 6, 30)
    assert firings[1].at == ist(FRIDAY, 6, 45)
    assert firings[-1].at == ist(FRIDAY, 15, 15)
    assert all(firing.slot is Slot.GLOBAL_SWEEP for firing in firings)


def test_next_firing_skips_to_monday_after_friday_close() -> None:
    firing = next_firing(ist(FRIDAY, 15, 20), [Slot.GLOBAL_SWEEP], NO_HOLIDAYS)
    assert firing is not None
    assert firing.at == ist(MONDAY, 6, 30)


def test_next_firing_is_strictly_after_now() -> None:
    firing = next_firing(ist(FRIDAY, 6, 30), [Slot.GLOBAL_SWEEP], NO_HOLIDAYS)
    assert firing is not None
    assert firing.at == ist(FRIDAY, 6, 45)


def test_nothing_enabled_means_nothing_scheduled() -> None:
    assert next_firing(ist(FRIDAY, 6), [], NO_HOLIDAYS) is None


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime.combine(FRIDAY, time(8, 0), tzinfo=IST), FRIDAY),
        (datetime.combine(FRIDAY, time(15, 29), tzinfo=IST), FRIDAY),
        # After the close the engines prepare Monday, from Friday's bar.
        (datetime.combine(FRIDAY, time(15, 30), tzinfo=IST), MONDAY),
        (datetime.combine(date(2026, 12, 5), time(11, 0), tzinfo=IST), MONDAY),
        (datetime.combine(MONDAY, time(9, 0), tzinfo=IST), MONDAY),
    ],
)
def test_session_ahead(moment: datetime, expected: date) -> None:
    assert session_ahead(moment, NO_HOLIDAYS) == expected
