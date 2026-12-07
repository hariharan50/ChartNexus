"""How open interest moved over the last N minutes: the maths behind ``get_oi_change``.

Pure: it takes the Multi OI series payload's arrays (one shared time axis, one OI
array per contract) and reports what changed between the frame nearest
``now - minutes`` and the latest frame. No I/O, so it is unit-testable without a
broker or a database.

Reading the sign (option writers' view, the usual Indian-market read):

* call OI **up**   → call writing: supply overhead, resistance
* call OI **down** → call unwinding: resistance giving way
* put OI **up**    → put writing: support underneath
* put OI **down**  → put unwinding: support giving way
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

_LABELS = {
    ("CE", True): "call writing",
    ("CE", False): "call unwinding",
    ("PE", True): "put writing",
    ("PE", False): "put unwinding",
}
TOP_N = 3


@dataclass(frozen=True, slots=True)
class ContractChange:
    strike: float
    option_type: str  # "CE" | "PE"
    start_oi: int
    end_oi: int

    @property
    def change(self) -> int:
        return self.end_oi - self.start_oi

    @property
    def label(self) -> str:
        return _LABELS[(self.option_type, self.change > 0)]


@dataclass(frozen=True, slots=True)
class OiChange:
    start: datetime
    end: datetime
    future_start: float | None
    future_end: float | None
    call_change: int
    put_change: int
    call_adds: tuple[ContractChange, ...]
    call_cuts: tuple[ContractChange, ...]
    put_adds: tuple[ContractChange, ...]
    put_cuts: tuple[ContractChange, ...]

    @property
    def minutes(self) -> int:
        return round((self.end - self.start).total_seconds() / 60)


def base_index(times: Sequence[datetime], minutes: int) -> int:
    """Index of the last frame at or before ``latest - minutes``; 0 when none is that old."""
    if not times:
        return 0
    cutoff = times[-1] - timedelta(minutes=minutes)
    index = 0
    for i, t in enumerate(times):
        if t <= cutoff:
            index = i
        else:
            break
    return index


def compute(
    times: Sequence[datetime],
    futures: Sequence[float | None],
    contracts: Sequence[dict[str, object]],
    minutes: int,
) -> OiChange | None:
    """The OI change over the last ``minutes``, or None with fewer than two frames."""
    if len(times) < 2:  # noqa: PLR2004 - two ends of a change
        return None
    start = base_index(times, minutes)
    end = len(times) - 1
    if start >= end:
        start = 0

    changes: list[ContractChange] = []
    for contract in contracts:
        series = contract.get("oi")
        side = str(contract.get("option_type", ""))
        if not isinstance(series, list) or side not in ("CE", "PE"):
            continue
        first, last = series[start], series[end]
        if not isinstance(first, int) or not isinstance(last, int):
            continue
        strike = contract.get("strike")
        if not isinstance(strike, (int, float)):
            continue
        changes.append(ContractChange(float(strike), side, first, last))

    def side_of(kind: str) -> list[ContractChange]:
        return [c for c in changes if c.option_type == kind and c.change != 0]

    calls, puts = side_of("CE"), side_of("PE")

    def top(rows: list[ContractChange], *, adds: bool) -> tuple[ContractChange, ...]:
        picked = [c for c in rows if (c.change > 0) == adds]
        picked.sort(key=lambda c: abs(c.change), reverse=True)
        return tuple(picked[:TOP_N])

    def fut(i: int) -> float | None:
        return futures[i] if i < len(futures) else None

    return OiChange(
        start=times[start],
        end=times[end],
        future_start=fut(start),
        future_end=fut(end),
        call_change=sum(c.change for c in calls),
        put_change=sum(c.change for c in puts),
        call_adds=top(calls, adds=True),
        call_cuts=top(calls, adds=False),
        put_adds=top(puts, adds=True),
        put_cuts=top(puts, adds=False),
    )


def bias(change: OiChange) -> str:
    """A one-phrase read of the net writer flow over the window."""
    calls, puts = change.call_change, change.put_change
    if puts > 0 and calls <= 0:
        return "bullish: put writers adding while calls unwind"
    if calls > 0 and puts <= 0:
        return "bearish: call writers adding while puts unwind"
    if calls > 0 and puts > 0:
        lean = "puts heavier (bullish tilt)" if puts > calls else "calls heavier (bearish tilt)"
        return f"both sides writing (range-building); {lean}"
    if calls < 0 and puts < 0:
        return "both sides unwinding (positions closing, a move may be starting)"
    return "flat: no meaningful writer flow"
