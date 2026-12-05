"""The daily slot table (SPEC §4), as data, plus "what runs next".

The runtime loop sleeps until :func:`next_firing` and runs that slot. Slots are
idempotent, so a restart that re-runs one is harmless. Only the slots listed
in ``enabled`` are scheduled: phases switch slots on as they are built.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from chartnexus.contexts.sitt.domain.clock import at_ist, is_trading_day
from chartnexus.contexts.sitt.domain.config import IST

_DAYS_AHEAD = 15


class Slot(StrEnum):
    NIGHT_BATCH = "night_batch"
    GLOBAL_SWEEP = "global_sweep"
    OPTIONS_ENGINE = "options_engine"
    PREOPEN_CAPTURE = "preopen_capture"
    LIVE_ENGINE = "live_engine"
    REVIEW = "review"


@dataclass(frozen=True, slots=True)
class SlotSpec:
    slot: Slot
    start: time
    #: Repeat every ``every_seconds`` until ``end`` (exclusive). One-shot if None.
    end: time | None = None
    every_seconds: int | None = None

    def firings(self, day: date) -> list[datetime]:
        first = at_ist(day, self.start)
        if self.end is None or self.every_seconds is None:
            return [first]
        last = at_ist(day, self.end)
        step = timedelta(seconds=self.every_seconds)
        out: list[datetime] = []
        moment = first
        while moment < last:
            out.append(moment)
            moment += step
        return out


#: The global sweep runs through the session too, not only until 09:15, so the
#: ticker strip and the intraday macro-shock alerts stay current (a deviation
#: from SPEC §4 recorded in DECISIONS.md).
SLOTS: tuple[SlotSpec, ...] = (
    SlotSpec(Slot.GLOBAL_SWEEP, time(6, 30), end=time(15, 30), every_seconds=15 * 60),
    SlotSpec(Slot.OPTIONS_ENGINE, time(8, 45)),
    SlotSpec(Slot.PREOPEN_CAPTURE, time(9, 0), end=time(9, 8, 30), every_seconds=30),
    SlotSpec(Slot.LIVE_ENGINE, time(9, 15), end=time(15, 30), every_seconds=60),
    SlotSpec(Slot.REVIEW, time(15, 35)),
    SlotSpec(Slot.NIGHT_BATCH, time(16, 0)),
)


@dataclass(frozen=True, slots=True, order=True)
class Firing:
    at: datetime
    slot: Slot


def firings_on(day: date, enabled: Iterable[Slot]) -> list[Firing]:
    wanted = set(enabled)
    found = [
        Firing(at=moment, slot=spec.slot)
        for spec in SLOTS
        if spec.slot in wanted
        for moment in spec.firings(day)
    ]
    return sorted(found)


def next_firing(
    now: datetime, enabled: Iterable[Slot], holidays: Collection[date]
) -> Firing | None:
    """The first enabled firing strictly after ``now`` on a trading day."""
    wanted = tuple(enabled)
    if not wanted:
        return None
    day = now.astimezone(IST).date()
    for offset in range(_DAYS_AHEAD):
        probe = day + timedelta(days=offset)
        if not is_trading_day(probe, holidays):
            continue
        for firing in firings_on(probe, wanted):
            if firing.at > now:
                return firing
    return None
