"""Module B: Macro Intelligence → Macro Pressure Index (MPI, -100..+100).

Core rule: crude, US yields and USD/INR going **up** is bearish for Indian
equities; the opposite is bullish. Five inputs are scored; the context inputs
(US 2Y, USD/JPY, gold, copper, the S&P future) only set regimes and alerts.

Per scored indicator::

    score = (changex0.60 + trendx0.25 + dangerx0.15) x regime_multiplier

``change`` is the -2..+2 band score of the move since the 15:30 IST close,
``trend`` the sign-adjusted 20-day SMA trend (-1/0/+1), ``danger`` -1 inside a
structural danger zone. The MPI is the weight-averaged score over the fresh
inputs, rescaled so ``full_scale`` maps to ±100. Stale inputs are left out and
the rest renormalised; confidence is the share of weight that was fresh.

Pure: no I/O. Every input arrives as an argument.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from chartnexus.contexts.sitt.domain.config import (
    CHANGE_BANDS,
    INDICATORS_BY_KEY,
    MacroConfig,
    ReadingConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailySeries
from chartnexus.contexts.sitt.domain.readings import MacroReading, stale_at
from chartnexus.contexts.sitt.domain.result import Alert, ModuleResult, Severity
from chartnexus.contexts.sitt.domain.scoring import band_score, rescale, sma_trend

MODULE = "macro"
MARKET_WIDE = "ALL"

#: Yield moves inside this many bp count as flat for the curve and 2Y tests.
_YIELD_FLAT_BP = 3.0
_FRONT_END_QUIET_Z = 1.0


@dataclass(frozen=True, slots=True)
class AdaptiveWeights:
    """Nightly weights (SPEC §5.B). ``weights`` sum to 1 over the scored keys."""

    as_of: date
    weights: Mapping[str, float]
    correlations: Mapping[str, float | None]
    samples: Mapping[str, int]
    #: The input with the highest |corr|: the "driver of the week".
    driver: str | None


@dataclass(frozen=True, slots=True)
class Regime:
    name: str
    label: str
    tone: str  # bullish / bearish / mixed / neutral / unknown
    multiplier: float
    applies_to: tuple[str, ...]
    reason: str


def compute_macro(
    *,
    readings: Mapping[str, MacroReading],
    daily: Mapping[str, DailySeries],
    weights: AdaptiveWeights | None,
    trade_date: date,
    run_slot: str,
    now: datetime,
    config: MacroConfig,
    reading_config: ReadingConfig,
) -> ModuleResult:
    fresh = {
        key: reading
        for key, reading in readings.items()
        if key in INDICATORS_BY_KEY
        and reading.chg_since_close is not None
        and not stale_at(reading, INDICATORS_BY_KEY[key], now)
    }

    def direction(key: str) -> int | None:
        """+1 up / -1 down / 0 flat for a fresh input, ``None`` if not fresh."""
        reading = fresh.get(key)
        if reading is None or reading.chg_since_close is None:
            return None
        band = CHANGE_BANDS.get(key)
        flat = (
            band.flat
            if band
            else (_YIELD_FLAT_BP if reading.unit.value == "bp" else config.risk_flat_pct)
        )
        move = reading.chg_since_close
        return 0 if abs(move) <= flat else (1 if move > 0 else -1)

    regimes = _regimes(direction, fresh)
    multiplier = {key: 1.0 for key, _ in config.base_weights}
    for regime in regimes:
        for key in regime.applies_to:
            multiplier[key] = multiplier.get(key, 1.0) * regime.multiplier

    base = dict(config.base_weights)
    base_total = sum(base.values())
    weight_for = _weights(base, weights)

    items: list[dict[str, Any]] = []
    weighted = 0.0
    used_weight = 0.0
    change_scores: dict[str, int] = {}
    data_ts: datetime | None = None
    for key, _ in config.base_weights:
        spec = INDICATORS_BY_KEY[key]
        reading = readings.get(key)
        series = daily.get(key)
        item: dict[str, Any] = {
            "key": key,
            "label": spec.label,
            "unit": spec.unit.value,
            "value": reading.value if reading else None,
            "change": reading.chg_since_close if reading else None,
            "zscore": reading.zscore if reading else None,
            "source": reading.source if reading else None,
            "data_ts": reading.data_ts.isoformat() if reading else None,
            "base_weight": round(base[key] / base_total, 4),
            "weight": round(weight_for[key], 4),
        }
        live = fresh.get(key)
        if live is None or live.chg_since_close is None:
            items.append({**item, "stale": True, "score": None})
            continue

        change_score = band_score(
            live.chg_since_close, CHANGE_BANDS[key], up_is_bearish=spec.up_is_bearish
        )
        change_scores[key] = change_score
        closes = series.closes() if series else []
        raw_trend = sma_trend(
            closes,
            period=reading_config.sma_sessions,
            slope_lookback=reading_config.sma_slope_lookback,
        )
        trend = -raw_trend if spec.up_is_bearish else raw_trend
        danger, danger_reason = _danger(key, live.value, series, config)
        indicator = (
            change_score * config.change_weight
            + trend * config.trend_weight
            + danger * config.danger_weight
        ) * multiplier[key]
        weighted += weight_for[key] * indicator
        used_weight += weight_for[key]
        data_ts = live.data_ts if data_ts is None else max(data_ts, live.data_ts)
        items.append(
            {
                **item,
                "stale": False,
                "change_score": change_score,
                "trend": trend,
                "trend_known": len(closes)
                >= reading_config.sma_sessions + reading_config.sma_slope_lookback,
                "danger": danger,
                "danger_reason": danger_reason,
                "multiplier": multiplier[key],
                "score": round(indicator, 4),
                "contribution": round(weight_for[key] * indicator, 4),
            }
        )

    alerts = _alerts(fresh, daily, regimes, config)
    payload: dict[str, Any] = {
        "regimes": [
            {
                "name": regime.name,
                "label": regime.label,
                "tone": regime.tone,
                "multiplier": regime.multiplier,
                "applies_to": list(regime.applies_to),
                "reason": regime.reason,
            }
            for regime in regimes
        ],
        "sectors": _sectors(direction),
        "fii": _fii(change_scores, config),
        "weights": {
            "kind": "adaptive" if weights else "base",
            "as_of": weights.as_of.isoformat() if weights else None,
            "driver": weights.driver if weights else None,
            "correlations": dict(weights.correlations) if weights else {},
        },
        "formula": (
            "indicator = (changex0.60 + trendx0.25 + dangerx0.15) x regime; "
            "MPI = Σ weightxindicator / Σ weight over fresh inputs, "
            f"rescaled so {config.full_scale} = ±100"
        ),
        "unavailable": ["India 10Y (no free intraday source)", "Japan 10Y"],
    }

    if used_weight == 0:
        return ModuleResult(
            module=MODULE,
            trade_date=trade_date,
            run_slot=run_slot,
            underlying=MARKET_WIDE,
            score=None,
            label="STALE",
            confidence=0.0,
            stale=True,
            data_ts=None,
            items=tuple(items),
            alerts=tuple(alerts),
            payload=payload,
        )

    mpi = round(rescale(weighted / used_weight, config.full_scale), 1)
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=MARKET_WIDE,
        score=mpi,
        label=mpi_label(mpi, config),
        confidence=round(min(1.0, used_weight), 3),
        stale=False,
        data_ts=data_ts,
        items=tuple(items),
        alerts=tuple(alerts),
        payload=payload,
    )


def mpi_label(score: float, config: MacroConfig) -> str:
    if score >= config.strong:
        return "STRONG TAILWIND"
    if score >= config.mild:
        return "MILD TAILWIND"
    if score <= -config.strong:
        return "STRONG HEADWIND"
    if score <= -config.mild:
        return "MILD HEADWIND"
    return "NEUTRAL"


def _weights(base: Mapping[str, float], adaptive: AdaptiveWeights | None) -> dict[str, float]:
    """Adaptive weights when a night's set covers every key, else the base set. Sum 1."""
    chosen = dict(base)
    if adaptive is not None and set(base) <= set(adaptive.weights):
        chosen = {key: adaptive.weights[key] for key in base}
    total = sum(chosen.values())
    return {key: value / total for key, value in chosen.items()}


def _danger(
    key: str, value: float, series: DailySeries | None, config: MacroConfig
) -> tuple[int, str]:
    """-1 inside a structural danger zone, with the reason; else 0."""
    if key == "BRENT" and value > config.brent_danger_level:
        return -1, f"Brent above ${config.brent_danger_level:.0f}"
    if series is None or not series.bars:
        return 0, ""
    closes = series.closes()
    if key == "USDINR":
        high = max(bar.high for bar in series.bars)
        if value >= high * (1 - config.usdinr_ath_tolerance_pct / 100):
            return -1, f"USD/INR within {config.usdinr_ath_tolerance_pct}% of its high {high:.2f}"
        return 0, ""
    if key in {"US10Y", "US5Y", "DXY"}:
        window = closes[-config.high_lookback_sessions - 1 : -1]
        if window and value >= max(window):
            return -1, f"at or above its {config.high_lookback_sessions}-session high"
    return 0, ""


def _regimes(direction: Any, fresh: Mapping[str, MacroReading]) -> list[Regime]:
    return [
        _yield_regime(direction),
        _curve(fresh),
        _crude_regime(direction),
        _rupee_regime(direction),
    ]


def _yield_regime(direction: Any) -> Regime:
    yields, spx = direction("US10Y"), direction("ES")
    scope = ("US10Y", "US5Y")
    if yields is None or spx is None:
        return Regime("yields_vs_spx", "UNKNOWN", "unknown", 1.0, (), "US 10Y or S&P not fresh")
    table: dict[tuple[int, int], Regime] = {
        (1, -1): Regime(
            "yields_vs_spx", "INFLATION_SCARE", "bearish", 1.0, scope, "Yields up, S&P down"
        ),
        (1, 1): Regime(
            "yields_vs_spx",
            "GROWTH_OPTIMISM",
            "mixed",
            0.5,
            scope,
            "Yields up with S&P up: half weight",
        ),
        (-1, 1): Regime(
            "yields_vs_spx", "GOLDILOCKS", "bullish", 1.0, scope, "Yields down, S&P up"
        ),
        (-1, -1): Regime(
            "yields_vs_spx",
            "RECESSION_FEAR",
            "bearish",
            -1.0,
            scope,
            "Yields down with S&P down: falling yields read as fear, sign inverted",
        ),
    }
    return table.get(
        (yields, spx), Regime("yields_vs_spx", "NEUTRAL", "neutral", 1.0, (), "No clear move")
    )


def _crude_regime(direction: Any) -> Regime:
    crude, spx = direction("BRENT"), direction("ES")
    gold, copper = direction("GOLD"), direction("COPPER")
    if crude is None:
        return Regime("crude", "UNKNOWN", "unknown", 1.0, (), "Brent not fresh")
    if crude > 0 and spx == -1 and gold == 1:
        return Regime(
            "crude", "SUPPLY_SHOCK", "bearish", 1.0, ("BRENT",), "Crude up, S&P down, gold up"
        )
    if crude > 0 and spx == 1 and copper == 1:
        return Regime(
            "crude",
            "DEMAND_LED",
            "mixed",
            0.5,
            ("BRENT",),
            "Crude up on growth (S&P and copper up): half weight",
        )
    if crude > 0:
        return Regime("crude", "CRUDE_UP", "bearish", 1.0, ("BRENT",), "Crude up")
    if crude < 0:
        return Regime("crude", "CRUDE_DOWN", "bullish", 1.0, ("BRENT",), "Crude down")
    return Regime("crude", "NEUTRAL", "neutral", 1.0, (), "Crude flat")


def _rupee_regime(direction: Any) -> Regime:
    rupee, dollar = direction("USDINR"), direction("DXY")
    if rupee is None:
        return Regime("rupee", "UNKNOWN", "unknown", 1.0, (), "USD/INR not fresh")
    if rupee > 0 and dollar is None:
        return Regime("rupee", "UNKNOWN", "unknown", 1.0, (), "DXY not fresh")
    if rupee > 0 and dollar > 0:
        return Regime(
            "rupee", "GLOBAL_USD", "bearish", 1.0, ("USDINR",), "Rupee weak with a strong dollar"
        )
    if rupee > 0:
        return Regime(
            "rupee",
            "INDIA_SPECIFIC",
            "bearish",
            1.5,
            ("USDINR",),
            "Rupee weak while the dollar is flat or down: x1.5",
        )
    if rupee < 0:
        return Regime("rupee", "RUPEE_STRENGTH", "bullish", 1.0, ("USDINR",), "Rupee firm")
    return Regime("rupee", "NEUTRAL", "neutral", 1.0, (), "Rupee flat")


def _curve(fresh: Mapping[str, MacroReading]) -> Regime:
    """Bear/bull steepening/flattening from the front end vs the 10Y (bp moves).

    The front end is the 2Y when it is fresh, else the 5Y (often the 2Y is
    only an end-of-day FRED print).
    """
    long_end = fresh.get("US10Y")
    front_key = "US2Y" if "US2Y" in fresh else "US5Y"
    front = fresh.get(front_key)
    if long_end is None or front is None:
        return Regime("curve", "UNKNOWN", "unknown", 1.0, (), "Front end or 10Y not fresh")
    d_long, d_front = long_end.chg_since_close or 0.0, front.chg_since_close or 0.0
    tenor = "2s10s" if front_key == "US2Y" else "5s10s"
    if abs(d_long) <= _YIELD_FLAT_BP and abs(d_front) <= _YIELD_FLAT_BP:
        return Regime("curve", "FLAT", "neutral", 1.0, (), f"{tenor}: no clear move")
    if d_long > 0 and d_front > 0:
        name = "BEAR_STEEPENING" if d_long > d_front else "BEAR_FLATTENING"
        return Regime("curve", name, "bearish", 1.0, (), f"{tenor}: yields up")
    if d_long < 0 and d_front < 0:
        if d_front < d_long:
            return Regime(
                "curve", "BULL_STEEPENING", "bullish", 1.0, (), f"{tenor}: front leads down"
            )
        return Regime("curve", "BULL_FLATTENING", "mixed", 1.0, (), f"{tenor}: long end leads down")
    return Regime("curve", "TWIST", "mixed", 1.0, (), f"{tenor}: ends moving apart")


def _alerts(
    fresh: Mapping[str, MacroReading],
    daily: Mapping[str, DailySeries],
    regimes: list[Regime],
    config: MacroConfig,
) -> list[Alert]:
    alerts: list[Alert] = []
    yen = fresh.get("USDJPY")
    if (
        yen is not None
        and yen.chg_since_close is not None
        and yen.chg_since_close <= config.yen_carry_pct
    ):
        alerts.append(
            Alert(
                "YEN_CARRY_UNWIND",
                f"USD/JPY {yen.chg_since_close:+.2f}% since the India close: carry unwind risk",
                Severity.CRITICAL,
            )
        )
    brent = fresh.get("BRENT")
    if (
        brent is not None
        and brent.chg_since_close is not None
        and abs(brent.chg_since_close) >= config.crude_shock_pct
    ):
        alerts.append(
            Alert(
                "CRUDE_SHOCK",
                f"Brent {brent.chg_since_close:+.2f}% since the India close",
                Severity.WARNING,
            )
        )
    rupee = fresh.get("USDINR")
    inr_daily = daily.get("USDINR")
    if rupee is not None and inr_daily is not None and inr_daily.bars:
        high = max(bar.high for bar in inr_daily.bars)
        if rupee.value > high:
            alerts.append(
                Alert("USDINR_HIGH", f"USD/INR {rupee.value:.2f}: a new high", Severity.CRITICAL)
            )
    if any(r.name == "rupee" and r.label == "INDIA_SPECIFIC" for r in regimes):
        alerts.append(
            Alert(
                "RUPEE_INDIA_SPECIFIC",
                "Rupee weak without a strong dollar: India-specific pressure",
                Severity.WARNING,
            )
        )
    long_z = fresh["US10Y"].zscore if "US10Y" in fresh else None
    for key in ("US2Y", "US5Y"):
        reading = fresh.get(key)
        if reading is None or reading.zscore is None:
            continue
        quiet_long = long_z is None or abs(long_z) < _FRONT_END_QUIET_Z
        if abs(reading.zscore) >= config.front_end_z and quiet_long:
            alerts.append(
                Alert(
                    "FRONT_END_SPIKE",
                    f"{INDICATORS_BY_KEY[key].label} move z {reading.zscore:+.1f} "
                    "with a quiet 10Y: policy repricing",
                    Severity.WARNING,
                )
            )
            break
    return alerts


#: Static sector map (SPEC §5.B): which sectors a move hurts and helps.
_SECTORS: dict[tuple[str, int], tuple[tuple[str, ...], tuple[str, ...]]] = {
    ("BRENT", 1): (("OMCs", "Paints", "Aviation", "Tyres", "FMCG"), ("ONGC", "Oil India")),
    ("BRENT", -1): (("ONGC", "Oil India"), ("OMCs", "Paints", "Aviation", "Tyres", "FMCG")),
    ("USDINR", 1): (("Importers", "OMCs", "Banks"), ("IT", "Pharma exporters")),
    ("USDINR", -1): (("IT", "Pharma exporters"), ("Importers", "OMCs", "Banks")),
    ("US10Y", 1): (("Financials", "High-valuation growth"), ()),
    ("US10Y", -1): ((), ("Banks", "NBFCs", "Realty", "Growth")),
}

_MOVE_NAMES = {
    ("BRENT", 1): "Crude up",
    ("BRENT", -1): "Crude down",
    ("USDINR", 1): "Rupee weak",
    ("USDINR", -1): "Rupee strong",
    ("US10Y", 1): "US yields up",
    ("US10Y", -1): "US yields down",
}


def _sectors(direction: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key in ("BRENT", "USDINR", "US10Y"):
        move = direction(key)
        if not move:
            continue
        hurt, helped = _SECTORS[(key, move)]
        out.append({"move": _MOVE_NAMES[(key, move)], "hurts": list(hurt), "helps": list(helped)})
    return out


def _fii(change_scores: Mapping[str, int], config: MacroConfig) -> dict[str, Any]:
    keys = ("DXY", "US10Y", "USDINR")
    present = [key for key in keys if key in change_scores]
    if len(present) < 2:  # noqa: PLR2004 - two of three inputs at least
        return {"label": "UNKNOWN", "score": None, "inputs": present, "graded": False}
    total = sum(change_scores[key] for key in present)
    label = (
        "FII_BUYERS"
        if total >= config.fii_threshold
        else "FII_SELLERS"
        if total <= -config.fii_threshold
        else "NEUTRAL"
    )
    # Graded against NSE's evening FII cash figure once Phase 4 brings it in.
    return {"label": label, "score": total, "inputs": present, "graded": False}
