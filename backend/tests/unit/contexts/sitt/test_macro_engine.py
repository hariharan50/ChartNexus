"""MPI: exact scores on fixtures, regimes, danger zones, alerts, fail-soft."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG, INDICATORS_BY_KEY, IST
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.macro import (
    AdaptiveWeights,
    compute_macro,
    mpi_label,
)
from chartnexus.contexts.sitt.domain.readings import MacroReading

pytestmark = pytest.mark.unit

NOW = datetime.combine(date(2026, 12, 7), time(8, 50), tzinfo=IST)
SESSION = date(2026, 12, 7)
MACRO = DEFAULT_CONFIG.macro


def reading(
    key: str,
    chg: float,
    *,
    value: float = 50.0,
    z: float | None = None,
    age_minutes: int = 5,
    stale: bool = False,
) -> MacroReading:
    spec = INDICATORS_BY_KEY[key]
    return MacroReading(
        key=key,
        value=value,
        data_ts=NOW - timedelta(minutes=age_minutes),
        chg_since_close=chg,
        unit=spec.unit,
        zscore=z,
        source="test",
        stale=stale,
    )


def flat_daily(
    key: str, close: float = 100.0, days: int = 80, high: float | None = None
) -> DailySeries:
    start = SESSION - timedelta(days=days)
    bars = tuple(
        DailyBar(start + timedelta(days=i), close, high or close, close, close) for i in range(days)
    )
    return DailySeries(key=key, bars=bars, source="test")


def run(
    readings: dict[str, MacroReading],
    daily: dict[str, DailySeries] | None = None,
    weights: AdaptiveWeights | None = None,
):
    return compute_macro(
        readings=readings,
        daily=daily or {},
        weights=weights,
        trade_date=SESSION,
        run_slot="test",
        now=NOW,
        config=MACRO,
        reading_config=DEFAULT_CONFIG.readings,
    )


def test_all_bearish_extremes_are_a_strong_headwind() -> None:
    result = run(
        {
            "BRENT": reading("BRENT", 3.0),  # > +2% → -2
            "US10Y": reading("US10Y", 10.0),  # > +8 bp → -2
            "US5Y": reading("US5Y", 9.0),
            "USDINR": reading("USDINR", 0.4),
            "DXY": reading("DXY", 0.6),
        }
    )
    # Each indicator: -2 x 0.60 = -1.2 (flat trend, no danger, no regime data).
    # MPI = -1.2 / 1.45 x 100 = -82.8.
    assert result.score == pytest.approx(-82.8)
    assert result.label == "STRONG HEADWIND"
    assert result.confidence == pytest.approx(1.0)


def test_a_stale_input_is_left_out_and_the_rest_renormalised() -> None:
    fresh_only = run({"BRENT": reading("BRENT", -1.0)})  # -1% → +1 → 0.6
    assert fresh_only.score == pytest.approx(round(0.6 / 1.45 * 100, 1))
    # Brent's base weight 0.25 of a total 0.85.
    assert fresh_only.confidence == pytest.approx(0.25 / 0.85, abs=1e-3)
    stale_too = run(
        {"BRENT": reading("BRENT", -1.0), "US10Y": reading("US10Y", 9, age_minutes=70 * 60)}
    )
    assert stale_too.score == fresh_only.score
    stale_item = next(item for item in stale_too.items if item["key"] == "US10Y")
    assert stale_item["stale"] is True and stale_item["score"] is None


def test_nothing_fresh_is_stale_with_no_score() -> None:
    result = run({"BRENT": reading("BRENT", 5.0, stale=True)})
    assert result.stale and result.score is None and result.label == "STALE"


def test_growth_optimism_halves_the_yield_penalty() -> None:
    scare = run({"US10Y": reading("US10Y", 10.0), "ES": reading("ES", -0.5)})
    growth = run({"US10Y": reading("US10Y", 10.0), "ES": reading("ES", 0.5)})
    assert {r["label"] for r in scare.payload["regimes"]} >= {"INFLATION_SCARE"}
    assert {r["label"] for r in growth.payload["regimes"]} >= {"GROWTH_OPTIMISM"}
    assert growth.score == pytest.approx(scare.score / 2, abs=0.1)


def test_recession_fear_inverts_falling_yields() -> None:
    goldilocks = run({"US10Y": reading("US10Y", -10.0), "ES": reading("ES", 0.5)})
    fear = run({"US10Y": reading("US10Y", -10.0), "ES": reading("ES", -0.5)})
    assert goldilocks.score is not None and goldilocks.score > 0
    assert fear.score == pytest.approx(-goldilocks.score)


def test_india_specific_rupee_weakness_weighs_more_and_alerts() -> None:
    global_usd = run({"USDINR": reading("USDINR", 0.2), "DXY": reading("DXY", 0.3)})
    india = run({"USDINR": reading("USDINR", 0.2), "DXY": reading("DXY", -0.1)})
    usd_inr = next(item for item in india.items if item["key"] == "USDINR")
    assert usd_inr["multiplier"] == pytest.approx(1.5)
    assert "RUPEE_INDIA_SPECIFIC" in {alert.code for alert in india.alerts}
    assert "RUPEE_INDIA_SPECIFIC" not in {alert.code for alert in global_usd.alerts}


def test_supply_shock_and_demand_led_crude() -> None:
    supply = run(
        {"BRENT": reading("BRENT", 1.0), "ES": reading("ES", -0.5), "GOLD": reading("GOLD", 0.5)}
    )
    demand = run(
        {"BRENT": reading("BRENT", 1.0), "ES": reading("ES", 0.5), "COPPER": reading("COPPER", 0.5)}
    )
    labels = lambda r: {x["label"] for x in r.payload["regimes"]}  # noqa: E731
    assert "SUPPLY_SHOCK" in labels(supply)
    assert "DEMAND_LED" in labels(demand)


def test_brent_above_ninety_is_a_danger_zone() -> None:
    calm = run({"BRENT": reading("BRENT", 0.0, value=85)})
    danger = run({"BRENT": reading("BRENT", 0.0, value=95)})
    item = next(item for item in danger.items if item["key"] == "BRENT")
    assert item["danger"] == -1
    assert calm.score == 0
    assert danger.score == pytest.approx(round(-0.15 / 1.45 * 100, 1))


def test_usdinr_near_its_high_is_danger_and_a_new_high_alerts() -> None:
    daily = {"USDINR": flat_daily("USDINR", close=90, high=93)}
    near = run({"USDINR": reading("USDINR", 0.0, value=92.9)}, daily)
    above = run({"USDINR": reading("USDINR", 0.0, value=93.5)}, daily)
    assert next(i for i in near.items if i["key"] == "USDINR")["danger"] == -1
    assert "USDINR_HIGH" not in {a.code for a in near.alerts}
    assert "USDINR_HIGH" in {a.code for a in above.alerts}


def test_yen_carry_and_crude_shock_alerts() -> None:
    result = run({"USDJPY": reading("USDJPY", -2.0), "BRENT": reading("BRENT", 2.5)})
    assert {"YEN_CARRY_UNWIND", "CRUDE_SHOCK"} <= {alert.code for alert in result.alerts}


def test_front_end_spike_alerts_when_the_10y_is_quiet() -> None:
    result = run({"US2Y": reading("US2Y", 9, z=2.4), "US10Y": reading("US10Y", 1, z=0.3)})
    assert "FRONT_END_SPIKE" in {alert.code for alert in result.alerts}


def test_fii_predictor() -> None:
    sellers = run(
        {
            "DXY": reading("DXY", 0.6),
            "US10Y": reading("US10Y", 10),
            "USDINR": reading("USDINR", 0.4),
        }
    )
    assert sellers.payload["fii"]["label"] == "FII_SELLERS"
    assert sellers.payload["fii"]["score"] == -6
    unknown = run({"DXY": reading("DXY", 0.6)})
    assert unknown.payload["fii"]["label"] == "UNKNOWN"


def test_adaptive_weights_replace_the_base_set() -> None:
    weights = AdaptiveWeights(
        as_of=SESSION,
        weights={"BRENT": 0.6, "US10Y": 0.1, "USDINR": 0.1, "US5Y": 0.1, "DXY": 0.1},
        correlations={},
        samples={},
        driver="BRENT",
    )
    result = run({"BRENT": reading("BRENT", -3.0), "US10Y": reading("US10Y", 10)}, weights=weights)
    # (0.6 x 1.2 + 0.1 x -1.2) / 0.7 = 0.857 → 59.1
    assert result.score == pytest.approx(59.1)
    assert result.payload["weights"]["driver"] == "BRENT"


@pytest.mark.parametrize(
    ("score", "label"),
    [
        (50, "STRONG TAILWIND"),
        (15, "MILD TAILWIND"),
        (14.9, "NEUTRAL"),
        (-15, "MILD HEADWIND"),
        (-50, "STRONG HEADWIND"),
    ],
)
def test_labels(score: float, label: str) -> None:
    assert mpi_label(score, MACRO) == label
