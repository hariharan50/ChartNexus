"""OI change over the last N minutes: the maths behind Hella's ``get_oi_change``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from chartnexus.contexts.copilot.domain import oi_change

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)  # 13:30 IST


def _times(n: int) -> list[datetime]:
    return [T0 + timedelta(minutes=i) for i in range(n)]


def _contract(strike: float, side: str, oi: list[int | None]) -> dict[str, object]:
    return {"strike": strike, "option_type": side, "oi": oi}


def test_base_index_picks_the_frame_at_or_before_the_cutoff() -> None:
    times = _times(61)
    assert oi_change.base_index(times, 30) == 30
    assert oi_change.base_index(times, 60) == 0
    # Asking for more than the archive holds starts at the first frame.
    assert oi_change.base_index(times, 500) == 0


def test_change_over_the_window_and_the_labels() -> None:
    times = _times(31)
    flat = [100] * 31
    contracts = [
        _contract(25800, "PE", [1000] * 20 + [5000] * 11),  # put writing +4000
        _contract(26000, "CE", [9000] * 25 + [6000] * 6),  # call unwinding -3000
        _contract(26100, "CE", [100] * 30 + [1100]),  # call writing +1000
        _contract(25700, "PE", flat),  # unchanged: ignored
    ]
    fut = [25850.0 + i for i in range(31)]

    change = oi_change.compute(times, fut, contracts, 30)

    assert change is not None
    assert change.minutes == 30
    assert change.put_change == 4000
    assert change.call_change == -2000
    assert [c.strike for c in change.put_adds] == [25800]
    assert change.put_adds[0].label == "put writing"
    assert change.call_cuts[0].label == "call unwinding"
    assert change.call_adds[0].change == 1000
    assert change.put_cuts == ()
    assert change.future_start == 25850.0 and change.future_end == 25880.0
    assert oi_change.bias(change).startswith("bullish")


def test_only_the_last_window_counts() -> None:
    times = _times(61)
    # Big put add in the first half hour, nothing after: a 15-min read is flat.
    contracts = [_contract(25800, "PE", [0] * 10 + [9000] * 51)]
    change = oi_change.compute(times, [], contracts, 15)
    assert change is not None
    assert change.put_change == 0
    assert oi_change.bias(change).startswith("flat")


def test_a_contract_listed_mid_window_is_skipped_not_read_as_zero() -> None:
    times = _times(31)
    contracts = [_contract(26200, "CE", [None] * 10 + [5000] * 21)]
    change = oi_change.compute(times, [], contracts, 30)
    assert change is not None
    assert change.call_change == 0


def test_top_three_by_size() -> None:
    times = _times(2)
    contracts = [_contract(25000 + 100 * i, "CE", [0, (i + 1) * 100]) for i in range(5)]
    change = oi_change.compute(times, [], contracts, 1)
    assert change is not None
    assert [c.strike for c in change.call_adds] == [25400, 25300, 25200]


def test_too_few_frames() -> None:
    assert oi_change.compute(_times(1), [], [], 30) is None
    assert oi_change.compute([], [], [], 30) is None


@pytest.mark.parametrize(
    ("calls", "puts", "start"),
    [
        (500, -200, "bearish"),
        (500, 900, "both sides writing"),
        (-500, -900, "both sides unwinding"),
    ],
)
def test_bias_reads(calls: int, puts: int, start: str) -> None:
    times = _times(2)
    contracts = [
        _contract(26000, "CE", [1000, 1000 + calls]),
        _contract(25800, "PE", [1000, 1000 + puts]),
    ]
    change = oi_change.compute(times, [], contracts, 1)
    assert change is not None
    assert oi_change.bias(change).startswith(start)
