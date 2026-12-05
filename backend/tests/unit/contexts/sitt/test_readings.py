"""Building a macro reading: change since the India close, and its z-score."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.domain.config import (
    INDICATORS_BY_KEY,
    IST,
    ReadingConfig,
    Unit,
)
from chartnexus.contexts.sitt.domain.readings import (
    MacroReading,
    Point,
    Series,
    build_reading,
    change,
    stale_at,
    value_at,
)

pytestmark = pytest.mark.unit

NO_HOLIDAYS: frozenset[date] = frozenset()
BRENT = INDICATORS_BY_KEY["BRENT"]
US10Y = INDICATORS_BY_KEY["US10Y"]
CONFIG = ReadingConfig()


def ist(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=IST)


def test_change_units() -> None:
    assert change(4.30, 4.21, Unit.BASIS_POINTS) == pytest.approx(9.0)
    assert change(81.3, 80.0, Unit.PERCENT) == pytest.approx(1.625)
    assert change(1.0, 0.0, Unit.PERCENT) is None


def test_value_at_takes_the_last_point_at_or_before() -> None:
    day = date(2026, 12, 3)
    points = (Point(ist(day, 15), 1.0), Point(ist(day, 15, 30), 2.0), Point(ist(day, 16), 3.0))
    assert value_at(points, ist(day, 15, 45)) == points[1]
    assert value_at(points, ist(day, 14)) is None


def _hourly(start: datetime, values: list[float]) -> tuple[Point, ...]:
    return tuple(Point(start + timedelta(hours=i), v) for i, v in enumerate(values))


def test_change_is_measured_from_the_india_close_not_the_us_day() -> None:
    thursday = date(2026, 12, 3)
    friday = date(2026, 12, 4)
    points = (
        Point(ist(thursday, 15, 0), 79.0),
        Point(ist(thursday, 15, 30), 80.0),  # the India close: the base
        Point(ist(friday, 6, 0), 81.0),
        Point(ist(friday, 8, 45), 81.3),
    )
    reading = build_reading(
        BRENT,
        Series(points=points, source="yahoo"),
        now=ist(friday, 8, 50),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.base_value == 80.0
    assert reading.chg_since_close == pytest.approx(1.625)
    assert reading.stale is False
    # Too little history for a z-score: none, never a made-up one.
    assert reading.zscore is None


def test_zscore_compares_the_same_window_over_previous_sessions() -> None:
    # 30 weekdays of a calm series, then a big overnight jump.
    days: list[date] = []
    probe = date(2026, 10, 20)
    while len(days) < 31:
        if probe.weekday() < 5:
            days.append(probe)
        probe += timedelta(days=1)
    points: list[Point] = []
    value = 4.00
    for index, day in enumerate(days[:-1]):
        # Each session: close at 15:30, then a small move by the next morning.
        points.append(Point(ist(day, 15, 30), value))
        drift = 0.01 if index % 2 else -0.01
        value += drift
        points.append(Point(ist(days[index + 1], 8, 0), value))
    today = days[-1]
    close_value = points[-2].value  # yesterday's 15:30 print, the base
    points.append(Point(ist(today, 8, 45), close_value + 0.10))  # +10 bp jump

    reading = build_reading(
        US10Y,
        Series(points=tuple(sorted(points, key=lambda p: p.at)), source="yahoo"),
        now=ist(today, 8, 50),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.chg_since_close == pytest.approx(10.0, abs=1e-6)
    assert reading.zscore is not None
    assert reading.zscore > 2.0


def test_a_print_from_before_the_india_close_is_stale_out_of_hours() -> None:
    thursday = date(2026, 12, 3)
    friday = date(2026, 12, 4)
    points = (Point(ist(thursday, 14), 80.0),)
    reading = build_reading(
        BRENT,
        Series(points=points, source="yahoo"),
        now=ist(friday, 9),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.stale is True


def test_old_data_is_stale_in_session() -> None:
    friday = date(2026, 12, 4)
    points = (Point(ist(friday, 6), 80.0),)
    reading = build_reading(
        BRENT,
        Series(points=points, source="yahoo"),
        now=ist(friday, 10),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.stale is True


def test_a_print_after_the_india_close_stands_while_india_is_shut() -> None:
    """A US-hours series (yields, US VIX) stops overnight: its last print is current."""
    thursday = date(2026, 12, 3)
    friday = date(2026, 12, 4)
    points = (Point(ist(thursday, 15, 30), 4.20), Point(ist(friday, 1, 20), 4.25))
    reading = build_reading(
        US10Y,
        Series(points=points, source="yahoo"),
        now=ist(friday, 8, 45),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.stale is False
    assert reading.chg_since_close == pytest.approx(5.0)


def test_friday_nights_prints_stand_through_the_weekend() -> None:
    friday = date(2026, 12, 4)
    saturday = date(2026, 12, 5)
    sunday = date(2026, 12, 6)
    monday = date(2026, 12, 7)
    es = MacroReading(
        key="ES",
        value=6800.0,
        data_ts=ist(saturday, 3, 29),
        chg_since_close=-0.67,
        unit=Unit.PERCENT,
        zscore=None,
        source="yahoo",
        stale=False,
    )
    spec = INDICATORS_BY_KEY["ES"]
    assert stale_at(es, spec, ist(saturday, 14)) is False
    assert stale_at(es, spec, ist(sunday, 22)) is False
    assert stale_at(es, spec, ist(monday, 9)) is False
    # Once India opens, the 30-minute window applies again.
    assert stale_at(es, spec, ist(monday, 9, 30)) is True
    # An Asian close from before Friday's India close holds no move since it.
    nikkei = MacroReading(
        key="NIKKEI",
        value=50000.0,
        data_ts=ist(friday, 12),
        chg_since_close=0.0,
        unit=Unit.PERCENT,
        zscore=None,
        source="yahoo",
        stale=False,
    )
    assert stale_at(nikkei, INDICATORS_BY_KEY["NIKKEI"], ist(saturday, 14)) is True
    # India VIX's own 15:30 close is a close, not a live print.
    vix = MacroReading(
        key="INDIAVIX",
        value=15.06,
        data_ts=ist(friday, 15, 30),
        chg_since_close=0.0,
        unit=Unit.PERCENT,
        zscore=None,
        source="yahoo",
        stale=False,
    )
    assert stale_at(vix, INDICATORS_BY_KEY["INDIAVIX"], ist(saturday, 14)) is True


def test_future_points_are_ignored_and_nothing_means_none() -> None:
    friday = date(2026, 12, 4)
    points = (Point(ist(friday, 10), 80.0),)
    reading = build_reading(
        BRENT,
        Series(points=points, source="yahoo"),
        now=ist(friday, 9),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is None


def test_a_point_stamped_during_the_sweep_still_counts() -> None:
    """GIFT is stamped with its fetch time, a moment after the sweep began."""
    friday = date(2026, 12, 4)
    started = ist(friday, 21, 3)
    points = (Point(started + timedelta(seconds=40), 25920.0),)
    reading = build_reading(
        INDICATORS_BY_KEY["GIFT"],
        Series(points=points, source="nseix"),
        now=started,
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.value == 25920.0
    assert reading.stale is False


def test_a_daily_fred_series_is_always_marked_delayed() -> None:
    points = (
        Point(datetime(2026, 12, 2, 21, tzinfo=IST), 4.20),
        Point(datetime(2026, 12, 3, 21, tzinfo=IST), 4.25),
    )
    reading = build_reading(
        US10Y,
        Series(points=points, source="fred", daily=True),
        now=ist(date(2026, 12, 4), 8),
        holidays=NO_HOLIDAYS,
        config=CONFIG,
    )
    assert reading is not None
    assert reading.stale is True
    assert reading.zscore is None
    assert reading.chg_since_close == pytest.approx(5.0)
