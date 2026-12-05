"""Gamma Map engine: score components, weights, regime, levels, pin read."""

from __future__ import annotations

from datetime import date

import pytest

from chartnexus.contexts.sitt.domain.config import DEFAULT_CONFIG
from chartnexus.contexts.sitt.domain.engines.gamma import GammaInput, compute_gamma
from tests.unit.contexts.sitt.chain_fixtures import TUESDAY, facts

pytestmark = pytest.mark.unit

MONDAY = date(2026, 12, 7)
CONFIG = DEFAULT_CONFIG.gamma


def run(trade_date: date = MONDAY, **overrides: object):  # type: ignore[no-untyped-def]
    return compute_gamma(
        underlying="NIFTY",
        chain=GammaInput(facts=facts(**overrides)),
        trade_date=trade_date,
        run_slot="t",
        config=CONFIG,
    )


def test_no_chain_is_stale_and_unscored() -> None:
    result = compute_gamma(
        underlying="NIFTY",
        chain=GammaInput(facts=None, missing="no broker"),
        trade_date=MONDAY,
        run_slot="t",
        config=CONFIG,
    )
    assert result.stale and result.score is None and result.label == "STALE"
    assert result.payload["missing"] == "no broker"


def test_score_is_the_weighted_components_rescaled() -> None:
    # PCR 1.2 → +1; build-up (300 - -100) / 400 x 2 = +2; spot mid-walls → 0;
    # max pain at spot → 0.  (0.30 x 1 + 0.25 x 2) / 1.0 / 2 x 100 = 40.
    result = run(pcr_near=1.2, put_oi_change_near=300, call_oi_change_near=-100)
    assert result.payload["components"] == {
        "pcr_near": 1.0,
        "oi_build": 2.0,
        "wall_position": 0.0,
        "max_pain_pull": 0.0,
    }
    assert result.score == 40.0
    assert result.label == "LONG GAMMA · OI BULLISH"
    assert not result.stale


def test_unknown_oi_change_drops_the_component_and_renormalises() -> None:
    result = run(pcr_near=1.2, put_oi_change_near=None, call_oi_change_near=None)
    assert result.payload["components"]["oi_build"] is None
    # 0.30 x 1 / (0.30 + 0.25 + 0.20) / 2 x 100
    assert result.score == pytest.approx(20.0)


def test_spot_near_the_call_wall_is_bearish_and_past_it_a_breakout() -> None:
    near_top = run(spot=25270.0, max_pain=25270.0)
    assert near_top.payload["components"]["wall_position"] == pytest.approx(-1.8)
    above = run(spot=25400.0, max_pain=25400.0)
    assert above.payload["components"]["wall_position"] == 1.0
    below = run(spot=24600.0, max_pain=24600.0, flip=24500.0)
    assert below.payload["components"]["wall_position"] == -1.0


def test_max_pain_pulls_and_is_capped() -> None:
    # 25100 is 0.4% above spot → 0.8; 26000 is 4% → capped at 2.
    assert run(max_pain=25100.0).payload["components"]["max_pain_pull"] == pytest.approx(0.8)
    assert run(max_pain=26000.0).payload["components"]["max_pain_pull"] == 2.0


def test_expiry_day_leans_on_max_pain_and_reads_the_pin() -> None:
    result = run(trade_date=TUESDAY, max_pain=25050.0)
    assert result.payload["expiry_day"] is True
    assert result.payload["weights"]["max_pain_pull"] == 0.40
    assert [a.code for a in result.alerts] == ["EXPIRY_PIN"]
    assert result.payload["pin"]["zone"] == [24700.0, 25050.0, 25300.0]
    # pull 0.2% / 0.5 = 0.4, the only non-zero component; no build-up, so the
    # weights renormalise over 0.80: 0.40 x 0.4 / 0.80 / 2 x 100 = 10.
    assert result.score == pytest.approx(10.0)


def test_regimes_around_the_flip() -> None:
    assert run(flip=24990.0).payload["regime"] == "AT_FLIP"  # 0.04% away
    short = run(flip=25200.0)
    assert short.payload["regime"] == "SHORT_GAMMA"
    assert "BELOW_FLIP" in [a.code for a in short.alerts]
    assert run(flip=None, net_gex=-5.0).payload["regime"] == "SHORT_GAMMA"


def test_levels_feed_the_ladder() -> None:
    names = {level.name: level.price for level in run(max_call_oi_strike=25500.0).levels}
    assert names == {
        "Call wall": 25300.0,
        "Put wall": 24700.0,
        "Gamma flip": 24800.0,
        "Max pain": 25000.0,
        "CE OI max": 25500.0,
    }
