"""Phase 5 domain: time-at-price profile, day labels, gap fills, naked POCs, Day-Type."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.domain.config import (
    IST,
    DayTypeConfig,
    GapConfig,
    LevelConfig,
    ProfileConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.daytype import DayFeatures, compute_daytype
from chartnexus.contexts.sitt.domain.engines.gap import bucket_odds
from chartnexus.contexts.sitt.domain.engines.structure import compute_structure
from chartnexus.contexts.sitt.domain.intraday import (
    DayLabel,
    DayRecord,
    MinuteBar,
    Shape,
    build_record,
    expected_move,
    first_break,
    gap_fills,
    label_day,
    naked_pocs,
    tpo_profile,
)

pytestmark = pytest.mark.unit

DAY = date(2026, 12, 4)
CONFIG = DayTypeConfig()


def bar(
    minute: int,
    low: float,
    high: float,
    *,
    open_: float | None = None,
    close: float | None = None,
    day: date = DAY,
) -> MinuteBar:
    """A bar ``minute`` minutes after 09:15 IST."""
    ts = datetime.combine(day, time(9, 15), IST) + timedelta(minutes=minute)
    return MinuteBar(
        ts=ts,
        open=open_ if open_ is not None else low,
        high=high,
        low=low,
        close=close if close is not None else high,
    )


# -- profile -----------------------------------------------------------------------


def test_tpo_profile_finds_the_busiest_price_and_a_70_percent_value_area() -> None:
    # 10 minutes at 100-105, 3 at 105-110, 1 at 95-100, 1 at 110-115.
    bars = [bar(i, 100.0, 104.9) for i in range(10)]
    bars += [bar(10 + i, 105.0, 109.9) for i in range(3)]
    bars += [bar(13, 95.0, 99.9), bar(14, 110.0, 114.9)]
    profile = tpo_profile(bars, tick=5.0, value_area=0.70)
    assert profile is not None
    assert profile.poc == 102.5
    # POC alone holds 10/15 = 67%; adding 105-110 (3) reaches 87%.
    assert (profile.val, profile.vah) == (100.0, 110.0)


def test_a_wide_minute_spreads_its_time_over_the_buckets_it_covers() -> None:
    profile = tpo_profile([bar(0, 100.0, 119.9)], tick=5.0, value_area=0.7)
    assert profile is not None
    assert dict(profile.counts) == {100.0: 0.25, 105.0: 0.25, 110.0: 0.25, 115.0: 0.25}


def test_empty_bars_have_no_profile() -> None:
    assert tpo_profile([], tick=5.0, value_area=0.7) is None


# -- labels ------------------------------------------------------------------------


def label(**kw: float | str | None) -> DayLabel:
    base: dict[str, float | str | None] = {
        "high": 110.0,
        "low": 100.0,
        "close": 109.0,
        "ib_high": 104.0,
        "ib_low": 101.0,
        "first_break": None,
        "sigma": 8.0,
    }
    base.update(kw)
    return label_day(config=CONFIG, **base)  # type: ignore[arg-type]


def test_trend_day_closes_near_an_extreme_with_a_big_range() -> None:
    assert label() is DayLabel.TREND


def test_range_day_is_small_and_closes_in_the_middle() -> None:
    assert label(high=105.0, low=100.0, close=102.5, ib_high=104.0, ib_low=100.5) is DayLabel.RANGE


def test_trap_breaks_the_first_hour_one_way_and_closes_beyond_the_other() -> None:
    trap = {"high": 106.0, "low": 100.5, "close": 100.8, "ib_high": 104.0, "ib_low": 101.0}
    assert label(**trap, first_break="up") is DayLabel.TRAP
    # The same day, broken downwards first, is not a trap.
    assert label(**trap, first_break="down") is not DayLabel.TRAP


def test_unknown_sigma_can_only_be_trap_or_other() -> None:
    assert label(sigma=None) is DayLabel.OTHER


def test_expected_move_from_vix() -> None:
    # 25,000 x 15% / sqrt(252) = 236.2 points.
    assert expected_move(25_000.0, 15.0) == pytest.approx(236.22, abs=0.01)
    assert expected_move(None, 15.0) is None


# -- gap fills -----------------------------------------------------------------------


def test_gap_up_filled_after_1030_but_by_the_close() -> None:
    bars = [bar(0, 101.0, 102.0, open_=101.5)]
    bars += [bar(i, 100.5, 101.5) for i in range(1, 75)]  # until 10:29, never <= 100
    bars += [bar(200, 99.8, 100.4)]  # 12:35
    assert gap_fills(bars, 100.0) == (False, True)


def test_gap_down_filled_in_the_first_hour() -> None:
    bars = [bar(0, 98.0, 99.0, open_=98.5), bar(30, 99.5, 100.2)]
    assert gap_fills(bars, 100.0) == (True, True)


def test_no_gap_has_no_fill() -> None:
    assert gap_fills([bar(0, 99.0, 101.0, open_=100.0)], 100.0) == (None, None)


# -- records ---------------------------------------------------------------------------


def record(day: date, **kw: object) -> DayRecord:
    base: dict[str, object] = {
        "underlying": "NIFTY",
        "day": day,
        "open": 100.0,
        "high": 110.0,
        "low": 95.0,
        "close": 108.0,
        "prev_close": 99.0,
        "ib_high": 104.0,
        "ib_low": 98.0,
        "poc": 102.5,
        "vah": 105.0,
        "val": 100.0,
        "shape": Shape.D,
        "label": DayLabel.OTHER,
        "prev_vix": 15.0,
        "cpr_width_pct": 0.3,
        "expiry": False,
        "filled_1030": None,
        "filled_close": None,
        "bars": 375,
    }
    base.update(kw)
    return DayRecord(**base)  # type: ignore[arg-type]


def test_build_record_uses_the_previous_record_and_daily_vix() -> None:
    bars = [bar(i, 100.0 + i * 0.1, 101.0 + i * 0.1, open_=100.2) for i in range(375)]
    prev = record(date(2026, 12, 3), close=99.0, high=100.0, low=98.0)
    built = build_record(
        underlying="NIFTY",
        day=DAY,
        bars=bars,
        prev=prev,
        prev_daily=None,
        prev_vix=15.0,
        profile_config=ProfileConfig(),
        daytype_config=CONFIG,
    )
    assert built is not None
    assert built.prev_close == 99.0
    assert built.open == 100.2
    assert built.bars == 375
    # Friday was NIFTY's expiry weekday before Sep 2025, Tuesday after: not an expiry.
    assert built.expiry is False
    assert built.cpr_width_pct == pytest.approx(0.0, abs=0.7)


def test_expiry_schedule_follows_the_effective_dates() -> None:
    assert CONFIG.expiry_weekday("NIFTY", date(2025, 8, 28)) == 3
    assert CONFIG.expiry_weekday("NIFTY", date(2026, 12, 8)) == 1
    assert CONFIG.expiry_weekday("SENSEX", date(2025, 3, 4)) == 1
    assert CONFIG.expiry_weekday("SENSEX", date(2026, 12, 10)) == 3


def test_first_break_is_the_side_left_first() -> None:
    assert first_break([bar(61, 101.0, 105.0), bar(62, 99.0, 103.0)], 104.0, 100.0) == "up"
    assert first_break([bar(61, 99.0, 103.0)], 104.0, 100.0) == "down"
    assert first_break([bar(61, 99.0, 105.0)], 104.0, 100.0) is None
    assert first_break([bar(61, 101.0, 103.0)], 104.0, 100.0) is None


def test_naked_pocs_are_the_untouched_ones_before_the_last_session() -> None:
    days = [date(2026, 11, 30) + timedelta(days=i) for i in range(4)]
    records = [
        record(days[0], poc=90.0, high=95.0, low=88.0),  # later days stay above 90: naked
        record(days[1], poc=100.0, high=104.0, low=96.0),  # day 3 trades 100: not naked
        record(days[2], poc=103.0, high=108.0, low=99.0),  # day 4 stays above 103: naked
        record(days[3], poc=106.0, high=109.0, low=104.0),  # the last: never naked
    ]
    assert [r.day for r in naked_pocs(records, 10)] == [days[0], days[2]]


# -- structure ------------------------------------------------------------------------


def test_structure_adds_the_previous_profile_and_naked_pocs() -> None:
    index = DailySeries(
        key="NIFTY",
        bars=(
            DailyBar(day=date(2026, 12, 3), open=100, high=105, low=95, close=99),
            DailyBar(day=DAY, open=100, high=110, low=95, close=108),
        ),
        source="t",
    )
    records = [record(date(2026, 12, 3), poc=80.0, high=85.0, low=78.0), record(DAY)]
    result = compute_structure(
        underlying="NIFTY",
        index=index,
        trade_date=date(2026, 12, 7),
        run_slot="t",
        config=LevelConfig(),
        records=records,
    )
    names = {level.name: level.price for level in result.levels}
    assert names["POC"] == 102.5
    assert (names["VAH"], names["VAL"]) == (105.0, 100.0)
    assert names["nPOC 03 Dec"] == 80.0
    assert result.payload["profile"]["shape"] == "D"


def test_structure_without_records_has_no_profile() -> None:
    index = DailySeries(
        key="NIFTY", bars=(DailyBar(day=DAY, open=1, high=2, low=1, close=2),), source="t"
    )
    result = compute_structure(
        underlying="NIFTY",
        index=index,
        trade_date=date(2026, 12, 7),
        run_slot="t",
        config=LevelConfig(),
    )
    assert result.payload["profile"] is None
    assert "POC" not in {level.name for level in result.levels}


# -- gap odds from records ----------------------------------------------------------------


def test_bucket_odds_count_fills_by_1030_when_records_exist() -> None:
    bars = (
        DailyBar(day=date(2026, 12, 1), open=100, high=100, low=100, close=100),
        DailyBar(day=date(2026, 12, 2), open=101, high=101.5, low=99.5, close=100.5),
        DailyBar(day=date(2026, 12, 3), open=101.5, high=103, low=101, close=102.5),
    )
    odds = bucket_odds(bars, 0.9, GapConfig(), {date(2026, 12, 2): True, date(2026, 12, 3): False})
    assert odds["filled_by_1030"] == 0.5
    assert odds["samples_1030"] == 2
    assert bucket_odds(bars, 0.9, GapConfig())["filled_by_1030"] is None


# -- Day-Type Predictor --------------------------------------------------------------------


def history(n: int, **kw: object) -> list[DayRecord]:
    start = date(2024, 1, 1)
    return [record(start + timedelta(days=i), **kw) for i in range(n)]


def predict(records: list[DayRecord], today: DayFeatures, **cfg: object) -> object:
    return compute_daytype(
        underlying="NIFTY",
        records=records,
        today=today,
        trade_date=date(2026, 12, 7),
        run_slot="t",
        config=replace(CONFIG, **cfg),  # type: ignore[arg-type]
        gap=GapConfig(),
        levels=LevelConfig(),
    )


TODAY = DayFeatures(gap_pct=0.4, vix=15.0, cpr_width_pct=0.3, prev_shape=Shape.D, expiry=False)


def test_daytype_is_stale_without_enough_history() -> None:
    result = predict(history(5, open=100.4, prev_close=100.0), TODAY)
    assert result.stale is True  # type: ignore[attr-defined]
    assert "backfill-bars" in result.payload["missing"]  # type: ignore[attr-defined]


def test_daytype_counts_exact_matches() -> None:
    # Every day: +0.4% gap (moderate up), VIX 15 (mid), CPR 0.3 (NORMAL), shape D, no expiry.
    days = history(40, open=100.4, prev_close=100.0)
    days = [
        replace(d, label=DayLabel.TREND if i % 4 == 0 else DayLabel.RANGE, filled_1030=i % 2 == 0)
        for i, d in enumerate(days)
    ]
    result = predict(days, TODAY)
    payload = result.payload  # type: ignore[attr-defined]
    assert payload["method"] == "exact"
    assert payload["sample"] == 39  # the first day has no previous shape
    assert payload["probabilities"]["range"] == pytest.approx(30 / 39, abs=0.001)
    assert payload["p_gap_fill_1030"] == pytest.approx(19 / 39, abs=0.001)
    assert result.label.startswith("RANGE")  # type: ignore[attr-defined]


def test_daytype_relaxes_features_in_order_then_falls_back_to_knn() -> None:
    days = history(40, open=100.4, prev_close=100.0, expiry=True)
    relaxed = predict(days, TODAY)
    assert relaxed.payload["method"] == "relaxed"  # type: ignore[attr-defined]
    assert relaxed.payload["relaxed"] == ["expiry"]  # type: ignore[attr-defined]

    far = history(40, open=98.0, prev_close=100.0)  # all -2% gaps: no gap match at all
    nearest = predict(far, TODAY, knn=10)
    assert nearest.payload["method"] == "k-NN"  # type: ignore[attr-defined]
    assert nearest.payload["sample"] == 10  # type: ignore[attr-defined]
