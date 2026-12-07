"""STRYX's computed structure, confluence score, style triggers, time filter and gate."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from chartnexus.contexts.stryx.domain import confluence, structure
from chartnexus.contexts.stryx.domain.structure import Bar

pytestmark = pytest.mark.unit

# 10:30 IST on Monday 7 Dec 2026: inside a prime window.
NOW = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)


def _zigzag(start: float, legs: list[float], step: float = 5.0) -> list[Bar]:
    """Bars walking from `start` through each leg target, `step` points per bar."""
    bars: list[Bar] = []
    price = start
    for target in legs:
        direction = 1 if target > price else -1
        while (target - price) * direction > 0:
            nxt = price + direction * step
            bars.append(
                Bar(high=max(price, nxt) + 1, low=min(price, nxt) - 1, close=nxt, open=price)
            )
            price = nxt
    return bars


def test_uptrend_and_bos_up() -> None:
    # Higher highs and higher lows, then a close above the last swing high.
    bars = _zigzag(100, [130, 115, 150, 135, 175])
    s = structure.analyse(bars)
    assert s.trend == "up"
    assert s.break_kind == "bos_up"
    assert s.direction == "up"
    assert s.last_swing_high == pytest.approx(151)


def test_change_of_character_against_a_downtrend() -> None:
    bars = _zigzag(200, [170, 185, 150, 165, 130, 145, 190])
    s = structure.analyse(bars)
    assert s.break_kind == "choch_up"


def test_bull_sweep_and_reclaim() -> None:
    bars = _zigzag(100, [130, 110, 140, 120, 135])
    swing_low = structure.analyse(bars).last_swing_low
    assert swing_low is not None
    # One bar wicks under the swing low and closes back above it.
    bars.append(Bar(high=136, low=swing_low - 6, close=swing_low + 4, open=135))
    s = structure.analyse(bars)
    assert s.sweep == "bull"
    assert s.sweep_level == pytest.approx(swing_low)


def test_atr_adx_and_expansion() -> None:
    bars = [*_zigzag(100, [300], step=4), Bar(high=330, low=300, close=328, open=301)]
    s = structure.analyse(bars)
    assert s.atr is not None and s.atr > 0
    assert s.adx is not None and s.adx > structure.ADX_TRENDING
    assert s.expansion is not None and s.expansion > structure.EXPANSION_RATIO


def test_ema_trend() -> None:
    assert structure.ema_trend([float(i) for i in range(100, 200)]) == "up"
    assert structure.ema_trend([float(i) for i in range(200, 100, -1)]) == "down"
    assert structure.ema_trend([1.0, 2.0]) == "range"


def _inputs(**overrides: object) -> confluence.ScanInputs:
    up = structure.analyse(_zigzag(25600, [25640, 25620, 25680, 25660, 25720]))
    base = confluence.ScanInputs(
        m5=up,
        m15=up,
        h1_trend="up",
        spot=25720.0,
        vwap=25680.0,
        pcr=1.1,
        call_oi_change=-50_000,
        put_oi_change=200_000,
        call_wall=26000.0,
        put_wall=25500.0,
        vix_change_pct=1.0,
        premiums_expensive=False,
        net_gex=-500.0,
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def test_everything_aligned_scores_ten_for_longs_and_little_for_shorts() -> None:
    inputs = _inputs()
    long = confluence.score(inputs, "long", now=NOW)
    short = confluence.score(inputs, "short", now=NOW)
    assert long.total == 10.0
    assert short.total < confluence.LIVE_THRESHOLD
    assert "30m OI flow 1.5/1.5" in long.breakdown()


def test_each_component_can_cost_points() -> None:
    full = confluence.score(_inputs(), "long", now=NOW).total
    assert confluence.score(_inputs(h1_trend="down"), "long", now=NOW).total == full - 1
    assert confluence.score(_inputs(call_oi_change=300_000), "long", now=NOW).total == full - 1.5
    assert confluence.score(_inputs(call_wall=25721.0), "long", now=NOW).total == full - 1
    assert confluence.score(_inputs(vix_change_pct=12.0), "long", now=NOW).total == full - 1
    # A wall already behind price is not in the way.
    assert confluence.score(_inputs(call_wall=25600.0), "long", now=NOW).total == full


def test_style_checks_name_what_is_met() -> None:
    verdicts = {c.style: c.verdict for c in confluence.style_checks(_inputs())}
    assert verdicts["Breakout"] == "MET"
    assert verdicts["No-Retracement"] == "MET"
    assert verdicts["Early"] == "NOT MET"
    # The same break with OI flowing the other way is only NEAR.
    against = {c.style: c.verdict for c in confluence.style_checks(_inputs(put_oi_change=-300_000))}
    assert against["Breakout"] == "NEAR"


@pytest.mark.parametrize(
    ("utc_hour", "utc_minute", "expiry", "allowed", "word"),
    [
        (3, 50, None, False, "09:30"),  # 09:20 IST
        (5, 0, None, True, "inside"),  # 10:30 IST
        (9, 35, None, False, "15:00"),  # 15:05 IST
        (9, 5, date(2026, 12, 7), False, "expiry"),  # 14:35 IST on expiry day
        (9, 5, date(2026, 12, 8), True, "inside"),
    ],
)
def test_time_verdict(
    utc_hour: int, utc_minute: int, expiry: date | None, allowed: bool, word: str
) -> None:
    verdict = confluence.time_verdict(
        datetime(2026, 12, 7, utc_hour, utc_minute, tzinfo=UTC), expiry=expiry
    )
    assert verdict.live_allowed is allowed
    assert word in verdict.reason


def test_weekend_is_closed() -> None:
    assert (
        confluence.time_verdict(datetime(2026, 12, 5, 5, 0, tzinfo=UTC), expiry=None).live_allowed
        is False
    )


def test_gate() -> None:
    state = confluence.ScanState()
    assert "no setup scan" in (confluence.gate(state, "long") or "")

    state.scores = {"long": 7.5, "short": 3.0}
    state.time_ok = True
    assert confluence.gate(state, "long") is None
    assert "below 7" in (confluence.gate(state, "short") or "")
    assert "no CE/PE" in (confluence.gate(state, None) or "")
    # A weak style must clear the higher bar.
    assert "below 8" in (
        confluence.gate(state, "long", style="Early", weak_styles=frozenset({"early"})) or ""
    )

    state.time_ok, state.time_reason = False, "after 15:00 IST"
    assert confluence.gate(state, "long") == "after 15:00 IST"


def test_direction_of() -> None:
    assert confluence.direction_of("NIFTY 25750 CE") == "long"
    assert confluence.direction_of("NIFTY 25750 PE · 8 Dec") == "short"
    assert confluence.direction_of("-") is None
