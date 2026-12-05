"""Phase 4 engines: Global Pulse (A), Gap (C), Flow & Positioning (G), Event Radar (H)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from chartnexus.contexts.sitt.domain.config import (
    EventConfig,
    FlowConfig,
    GapConfig,
    GlobalConfig,
    Unit,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.events import compute_events
from chartnexus.contexts.sitt.domain.engines.flow import compute_flow, ordinal, streak
from chartnexus.contexts.sitt.domain.engines.gap import (
    GapInputs,
    GiftEstimate,
    PreOpen,
    bucket_odds,
    compute_gap,
    gift_gap,
)
from chartnexus.contexts.sitt.domain.engines.global_pulse import compute_global
from chartnexus.contexts.sitt.domain.events import CalendarEvent, EventKind, Headline, Impact
from chartnexus.contexts.sitt.domain.flows import BuildUp, FlowDay
from chartnexus.contexts.sitt.domain.headline_rules import keyword_score
from chartnexus.contexts.sitt.domain.readings import MacroReading

pytestmark = pytest.mark.unit

MONDAY = date(2026, 12, 7)
FRIDAY = date(2026, 12, 4)
#: Friday 21:00 IST.
NOW = datetime(2026, 12, 4, 15, 30, tzinfo=UTC)


def reading(
    key: str, change: float | None, *, value: float = 100.0, age_minutes: int = 5
) -> MacroReading:
    return MacroReading(
        key=key,
        value=value,
        data_ts=NOW - timedelta(minutes=age_minutes),
        chg_since_close=change,
        unit=Unit.PERCENT,
        zscore=None,
        source="test",
        stale=False,
    )


def index(closes: list[tuple[float, float, float, float]], *, last: date = FRIDAY) -> DailySeries:
    """Bars ending on ``last``, one per calendar day (weekends don't matter here)."""
    start = last - timedelta(days=len(closes) - 1)
    return DailySeries(
        key="NIFTY",
        bars=tuple(
            DailyBar(day=start + timedelta(days=i), open=o, high=h, low=lo, close=c)
            for i, (o, h, lo, c) in enumerate(closes)
        ),
        source="test",
    )


# -- Global Pulse ---------------------------------------------------------------


def test_global_strong_risk_on_when_everything_rallies() -> None:
    readings = {
        "SPX": reading("SPX", 1.5),
        "NASDAQ": reading("NASDAQ", 1.5),
        "ES": reading("ES", 1.0),
        "NQ": reading("NQ", 1.0),
        "NIKKEI": reading("NIKKEI", 1.5),
        "ADR_HDB": reading("ADR_HDB", 1.5),
        "USVIX": reading("USVIX", -3.0, value=13.0),
    }
    result = compute_global(
        readings=readings,
        adr_weights={"ADR_HDB": 13.2},
        trade_date=MONDAY,
        run_slot="t",
        now=NOW,
        config=GlobalConfig(),
    )
    # Every fresh part scores +2: (0.2+0.2+0.15+0.15+0.15) x 2 / 0.85 / 2 x 100 = 100.
    assert result.score == 100.0
    assert result.label == "STRONG RISK-ON"
    assert result.underlying == "ALL"
    # Gold, copper, HK tech missing: 0.85 of 1.0 weight is fresh.
    assert result.confidence == 0.85


def test_global_drops_stale_readings_and_raises_alerts() -> None:
    readings = {
        "ES": reading("ES", -1.8),
        "SPX": reading("SPX", -3.0, age_minutes=24 * 60),  # older than its 18 h
        "NIKKEI": reading("NIKKEI", -3.5),
        "USVIX": reading("USVIX", 4.0, value=27.0),
    }
    result = compute_global(
        readings=readings,
        adr_weights={},
        trade_date=MONDAY,
        run_slot="t",
        now=NOW,
        config=GlobalConfig(),
    )
    rows = {row["name"]: row for row in result.items}
    assert rows["US cash"]["value"] is None
    assert result.label == "STRONG RISK-OFF"
    assert {alert.code for alert in result.alerts} == {"US_VIX_HIGH", "ES_SELLOFF", "NIKKEI_DROP"}


def test_global_weights_adrs_by_index_weight() -> None:
    readings = {"ADR_HDB": reading("ADR_HDB", 1.0), "ADR_WIT": reading("ADR_WIT", -1.0)}
    result = compute_global(
        readings=readings,
        adr_weights={"ADR_HDB": 9.0, "ADR_WIT": 1.0},
        trade_date=MONDAY,
        run_slot="t",
        now=NOW,
        config=GlobalConfig(),
    )
    adrs = next(row for row in result.items if row["name"] == "ADRs")
    assert adrs["value"] == pytest.approx(0.8)


def test_global_with_nothing_fresh_is_stale() -> None:
    result = compute_global(
        readings={}, adr_weights={}, trade_date=MONDAY, run_slot="t", now=NOW, config=GlobalConfig()
    )
    assert result.stale is True
    assert result.score is None


# -- Gap Engine -----------------------------------------------------------------


def test_gift_gap_takes_the_premium_from_the_futures_close() -> None:
    estimate = gift_gap(
        gift=25_200.0, prev_close=25_000.0, futures_close=25_100.0, basis_history=[], at=None
    )
    assert estimate is not None
    # GIFT 25,200 - premium 100 = fair 25,100 vs 25,000: +0.4%.
    assert estimate.pct == pytest.approx(0.4)
    assert estimate.basis == "futures close"


def test_gift_gap_falls_back_to_the_basis_median_then_gives_up() -> None:
    estimate = gift_gap(
        gift=25_200.0,
        prev_close=25_000.0,
        futures_close=None,
        basis_history=[40.0, 60.0, 500.0],
        at=None,
    )
    assert estimate is not None
    assert estimate.premium == 60.0
    assert estimate.basis == "basis median (3 sessions)"
    assert (
        gift_gap(gift=25_200.0, prev_close=25_000.0, futures_close=None, basis_history=[], at=None)
        is None
    )


def test_gap_blends_gift_adr_and_macro() -> None:
    result = compute_gap(
        underlying="NIFTY",
        index=index([(24_900, 25_050, 24_850, 25_000)]),
        inputs=GapInputs(gift=GiftEstimate(pct=0.5, basis="futures close"), adr_pct=1.0, mpi=50.0),
        trade_date=MONDAY,
        run_slot="t",
        config=GapConfig(),
    )
    # 0.6 x 0.5 + 0.2 x 1.0 + 0.2 x (50 / 100 x 0.4) = 0.54%.
    assert result.payload["pct"] == pytest.approx(0.54)
    assert result.payload["range_pct"] == pytest.approx([0.14, 0.94])
    assert result.score == 67.5
    assert result.label == "GAP UP +0.54% · BLEND"
    assert result.confidence == 1.0
    names = {level.name: round(level.price, 1) for level in result.levels}
    assert names == {
        "Expected open": 25_135.0,
        "Gap range high": 25_235.0,
        "Gap range low": 25_035.0,
    }


def test_gap_without_gift_is_less_confident() -> None:
    result = compute_gap(
        underlying="NIFTY",
        index=index([(24_900, 25_050, 24_850, 25_000)]),
        inputs=GapInputs(adr_pct=-0.5),
        trade_date=MONDAY,
        run_slot="t",
        config=GapConfig(),
    )
    assert result.payload["pct"] == pytest.approx(-0.5)
    # 0.2 of 1.0 weight, x 0.6 for having no quoted (GIFT) estimate.
    assert result.confidence == 0.12
    assert result.label.startswith("GAP DOWN")
    # No quoted price: shown, but kept off the Level Ladder.
    assert result.levels == ()


def test_pre_open_price_overrides_the_blend() -> None:
    result = compute_gap(
        underlying="NIFTY",
        index=index([(24_900, 25_050, 24_850, 25_000)]),
        inputs=GapInputs(
            gift=GiftEstimate(pct=1.0, basis="futures close"),
            preopen=PreOpen(price=25_050.0, at=NOW),
        ),
        trade_date=MONDAY,
        run_slot="t",
        config=GapConfig(),
    )
    assert result.payload["basis"] == "PRE-OPEN"
    assert result.payload["pct"] == pytest.approx(0.2)
    assert result.label == "FLAT +0.20% · PRE-OPEN"
    assert [level.name for level in result.levels] == ["Expected open"]


def test_gap_with_no_estimate_is_stale() -> None:
    result = compute_gap(
        underlying="NIFTY",
        index=index([(24_900, 25_050, 24_850, 25_000)]),
        inputs=GapInputs(),
        trade_date=MONDAY,
        run_slot="t",
        config=GapConfig(),
    )
    assert result.stale is True


def test_bucket_odds_count_same_bucket_same_direction_gaps() -> None:
    bars = index(
        [
            (100.0, 100.0, 100.0, 100.0),
            # +1.0% gap up, filled (low 99.5 <= 100), closed below its open.
            (101.0, 101.5, 99.5, 100.5),
            # +1.0% gap up from 100.5, not filled, continued (close > open).
            (101.5, 103.0, 101.0, 102.5),
            # -1.0% gap down: other direction, ignored for an up gap.
            (101.475, 102.0, 101.0, 101.2),
            # +0.1% flat: other bucket.
            (101.3, 101.5, 101.0, 101.4),
        ]
    ).bars
    odds = bucket_odds(bars, 0.9, GapConfig())
    assert odds["bucket"] == "large"
    assert odds["samples"] == 2
    assert odds["filled_by_close"] == 0.5
    assert odds["continuation"] == 0.5


# -- Flow & Positioning -----------------------------------------------------------


def _oi_day(session: date, long: int, short: int, **cash: float) -> FlowDay:
    return FlowDay(
        session=session,
        fii_fut_long=long,
        fii_fut_short=short,
        fii_call_long=100,
        fii_call_short=100,
        fii_put_long=100,
        fii_put_short=100,
        **cash,  # type: ignore[arg-type]
    )


def test_flow_combines_cash_futures_and_buildup() -> None:
    flows = [
        _oi_day(date(2026, 12, 3), 40_000, 130_000, fii_cash=-100.0, dii_cash=50.0),
        _oi_day(date(2026, 12, 4), 60_000, 130_000, fii_cash=2_500.0, dii_cash=-300.0),
    ]
    buildup = BuildUp(state="long_buildup", price_pct=0.5, oi_pct=2.0, at=NOW, session=FRIDAY)
    result = compute_flow(
        underlying="NIFTY",
        flows=flows,
        buildup=buildup,
        trade_date=MONDAY,
        run_slot="t",
        config=FlowConfig(),
    )
    # Cash +2,500 cr > 2,000: +2. Net long +20,000 contracts > 15,000: +2. Long build-up +2.
    assert result.score == 100.0
    assert result.label == "SUPPORTIVE · FII cash +2,500 cr"
    assert result.payload["cash"]["streak"] == 1


def test_flow_older_than_a_session_is_stale() -> None:
    flows = [FlowDay(session=date(2026, 12, 2), fii_cash=1_000.0)]
    result = compute_flow(
        underlying="NIFTY",
        flows=flows,
        buildup=None,
        trade_date=MONDAY,
        run_slot="t",
        config=FlowConfig(),
    )
    assert result.stale is True


def test_flow_claims_no_percentile_on_a_short_history() -> None:
    flows = [_oi_day(FRIDAY - timedelta(days=i), 40_000 + i, 130_000) for i in range(5)]
    result = compute_flow(
        underlying="NIFTY",
        flows=flows,
        buildup=None,
        trade_date=MONDAY,
        run_slot="t",
        config=FlowConfig(),
    )
    assert result.payload["positioning"]["long_ratio_percentile"] is None
    assert not result.alerts


def test_flow_flags_an_extreme_long_ratio_once_history_is_long_enough() -> None:
    days = [FRIDAY - timedelta(days=i) for i in range(80)][::-1]
    flows = [_oi_day(day, 30_000, 130_000) for day in days[:-1]]
    flows.append(_oi_day(days[-1], 90_000, 130_000))
    result = compute_flow(
        underlying="NIFTY",
        flows=flows,
        buildup=None,
        trade_date=MONDAY,
        run_slot="t",
        config=FlowConfig(),
    )
    assert result.payload["positioning"]["long_ratio_percentile"] == 100.0
    assert "POSITIONING_EXTREME" in {alert.code for alert in result.alerts}


@pytest.mark.parametrize(
    ("value", "text"), [(91.0, "91st"), (92.4, "92nd"), (93, "93rd"), (11, "11th"), (95, "95th")]
)
def test_ordinal(value: float, text: str) -> None:
    assert ordinal(value) == text


def test_streak_counts_the_latest_sign() -> None:
    assert streak([100.0, -50.0, -20.0, -10.0]) == -3
    assert streak([-1.0, 5.0]) == 1
    assert streak([]) == 0


# -- Event Radar -------------------------------------------------------------------


def _headline(title: str, impact: int, direction: int, hours_ago: float = 1.0) -> Headline:
    return Headline(
        key=title,
        title=title,
        link="",
        source="test",
        published_at=NOW - timedelta(hours=hours_ago),
        impact=impact,
        direction=direction,
        reason="",
        scorer="keywords",
    )


def _radar(events: list[CalendarEvent], headlines: list[Headline], *, expiry: date | None = None):  # type: ignore[no-untyped-def]
    return compute_events(
        underlying="NIFTY",
        events=events,
        headlines=headlines,
        expiry=expiry,
        heavyweights={"HDFCBANK", "RELIANCE"},
        calendar_ok=True,
        trade_date=MONDAY,
        run_slot="t",
        now=NOW,
        config=EventConfig(),
    )


def test_an_india_high_impact_event_makes_risk_high() -> None:
    rbi = CalendarEvent(
        day=MONDAY,
        title="RBI policy",
        country="IN",
        impact=Impact.HIGH,
        kind=EventKind.POLICY,
        source="owner",
    )
    result = _radar([rbi], [])
    assert result.label == "EVENT RISK HIGH"
    assert [alert.code for alert in result.alerts] == ["EVENT_RISK_HIGH"]


def test_a_us_release_overnight_is_medium_not_high() -> None:
    nfp = CalendarEvent(
        day=MONDAY,
        title="Non-Farm Payrolls",
        country="USD",
        impact=Impact.HIGH,
        kind=EventKind.MACRO,
        source="forexfactory",
        at=datetime(2026, 12, 7, 19, 0, tzinfo=UTC),  # 00:30 IST, outside the session
    )
    assert _radar([nfp], []).payload["risk"] == "MED"


def test_expiry_and_heavyweight_results_are_medium_and_others_ignored() -> None:
    results = [
        CalendarEvent(
            day=MONDAY,
            title=f"{symbol} results",
            country="IN",
            impact=Impact.MEDIUM,
            kind=EventKind.RESULTS,
            source="nse",
            symbol=symbol,
        )
        for symbol in ("HDFCBANK", "TINYCO")
    ]
    result = _radar(results, [], expiry=MONDAY)
    assert result.payload["risk"] == "MED"
    reasons = result.payload["reasons"]["med"]
    assert len(reasons) == 2
    assert any("HDFCBANK" in reason for reason in reasons)
    assert any("expiry" in reason for reason in reasons)
    assert not any("TINYCO" in str(item["value"]) for item in result.items)


def test_headline_bias_is_impact_weighted_and_old_news_is_dropped() -> None:
    headlines = [
        _headline("Fed cuts rates", 3, 1),
        _headline("Crude jumps", 2, -1),
        _headline("Old war news", 3, -1, hours_ago=30),
    ]
    result = _radar([], headlines)
    # (3 x 1 + 2 x -1) / 2 = 0.5; one market-moving headline.
    assert result.payload["headline_bias"] == 0.5
    assert result.payload["reasons"]["med"] == ["1 market-moving headline(s)"]
    assert result.payload["risk"] == "MED"


def test_no_events_and_no_news_is_low() -> None:
    result = _radar([], [])
    assert result.label == "EVENT RISK LOW"
    assert result.items[0]["value"] == "No scheduled events"


# -- keyword scorer -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "impact", "direction"),
    [
        ("RBI cuts repo rate by 25 bps", 3, 1),
        ("RBI hikes rates, banks slump", 3, -1),
        ("Sensex surges 800 points on FII inflows", 2, 1),
        ("Crude oil prices tumble as OPEC raises output", 2, -1),
        ("Company announces new office in Pune", 0, 0),
    ],
)
def test_keyword_score(title: str, impact: int, direction: int) -> None:
    got_impact, got_direction, _ = keyword_score(title)
    assert (got_impact, got_direction) == (impact, direction)
