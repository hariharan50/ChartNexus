"""Module E: Gamma Map (SPEC §5.E) → Gamma/OI score, regime, walls, pin read.

The exposure maths (per-strike GEX, the flip, walls, max pain, PCR) is reused
from ``options_analytics`` through the bridge and arrives here as
``ChainFacts``. This engine turns the facts into a directional score for the
Master Bias, a regime, ladder levels and the expiry-day pin read.

**Regime.** Above the flip with net exposure positive → LONG_GAMMA: dealer
hedging damps moves (pin / range). Within 0.1% of the flip → AT_FLIP (in
transition). Otherwise SHORT_GAMMA: hedging amplifies moves (trend). The dealer-positioning assumption is approximate in India.

**Score** (-100..+100, positive = bullish), four components on -2..+2:

* PCR near ATM: put writing under spot is support.
* OI build-up near ATM: (put change - call change) / gross change x 2,
  against SITT's previous-session chain (Kite publishes no previous OI).
* Position between the put wall (support, +2) and the call wall (-2); more
  than a strike beyond a wall reads as a break (-1 under, +1 over).
* Max-pain pull: spot is drawn towards max pain, ±1 per ``max_pain_unit_pct``.

Weighted (expiry day leans on max pain) and rescaled. Not a stale chain, never
a mock one: those return STALE with no score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from chartnexus.contexts.sitt.domain.chain import ChainFacts
from chartnexus.contexts.sitt.domain.config import GammaConfig
from chartnexus.contexts.sitt.domain.result import (
    Alert,
    Level,
    LevelKind,
    ModuleResult,
    Severity,
)

MODULE = "gamma"
_FULL = 2.0


@dataclass(frozen=True, slots=True)
class GammaInput:
    facts: ChainFacts | None
    #: Why there are no usable facts, when there are none.
    missing: str = ""


def compute_gamma(
    *,
    underlying: str,
    chain: GammaInput,
    trade_date: date,
    run_slot: str,
    config: GammaConfig,
) -> ModuleResult:
    facts = chain.facts
    if facts is None:
        return ModuleResult(
            module=MODULE,
            trade_date=trade_date,
            run_slot=run_slot,
            underlying=underlying,
            score=None,
            label="STALE",
            confidence=0.0,
            stale=True,
            data_ts=None,
            payload={"missing": chain.missing or "no option chain captured yet"},
        )

    expiry_day = facts.expiry == trade_date
    components = {
        "pcr_near": _pcr_score(facts.pcr_near, config),
        "oi_build": _build_score(facts.put_oi_change_near, facts.call_oi_change_near),
        "wall_position": _wall_score(facts),
        "max_pain_pull": _pain_score(facts, config),
    }
    weights = dict(
        zip(
            components,
            config.weights_expiry if expiry_day else config.weights_normal,
            strict=True,
        )
    )
    used = {key: value for key, value in components.items() if value is not None}
    total_weight = sum(weights[key] for key in used)
    score = (
        round(
            sum(weights[key] * value for key, value in used.items()) / total_weight / _FULL * 100, 1
        )
        if total_weight
        else 0.0
    )
    score = max(-100.0, min(100.0, score))

    regime = regime_of(facts, config)
    direction = "OI BULLISH" if score >= 15 else "OI BEARISH" if score <= -15 else "OI NEUTRAL"  # noqa: PLR2004

    levels: list[Level] = []
    if facts.call_wall is not None:
        levels.append(Level(facts.call_wall, "Call wall", LevelKind.RESISTANCE, MODULE))
    if facts.put_wall is not None:
        levels.append(Level(facts.put_wall, "Put wall", LevelKind.SUPPORT, MODULE))
    if facts.flip is not None:
        levels.append(Level(facts.flip, "Gamma flip", LevelKind.PIVOT, MODULE))
    if facts.max_pain is not None:
        levels.append(Level(facts.max_pain, "Max pain", LevelKind.PIVOT, MODULE))
    if facts.max_call_oi_strike is not None and facts.max_call_oi_strike != facts.call_wall:
        levels.append(Level(facts.max_call_oi_strike, "CE OI max", LevelKind.RESISTANCE, MODULE))
    if facts.max_put_oi_strike is not None and facts.max_put_oi_strike != facts.put_wall:
        levels.append(Level(facts.max_put_oi_strike, "PE OI max", LevelKind.SUPPORT, MODULE))

    alerts: list[Alert] = []
    pin: dict[str, Any] | None = None
    if expiry_day and facts.max_pain:
        distance = (facts.spot - facts.max_pain) / facts.spot * 100
        pin = {
            "max_pain": facts.max_pain,
            "distance_pct": round(distance, 3),
            "max_call_oi": facts.max_call_oi_strike,
            "max_put_oi": facts.max_put_oi_strike,
            "zone": sorted(
                {
                    strike
                    for strike in (
                        facts.max_pain,
                        facts.max_put_oi_strike,
                        facts.max_call_oi_strike,
                    )
                    if strike is not None
                }
            ),
        }
        if abs(distance) <= config.pin_alert_pct:
            alerts.append(
                Alert(
                    "EXPIRY_PIN",
                    f"Expiry day: spot within {abs(distance):.2f}% of max pain {facts.max_pain:.0f}",
                    Severity.INFO,
                )
            )
    if regime == "SHORT_GAMMA" and facts.flip is not None:
        alerts.append(
            Alert(
                "BELOW_FLIP",
                f"Spot below the gamma flip {facts.flip:.0f}: dealer hedging can amplify moves",
                Severity.INFO,
            )
        )

    items: list[dict[str, Any]] = [
        {"name": "Regime", "value": regime.replace("_", " ")},
        {"name": "Spot", "value": round(facts.spot, 2), "note": facts.expiry.isoformat()},
        {"name": "Gamma flip", "value": _r(facts.flip)},
        {"name": "Net GEX (cr / 1%)", "value": round(facts.net_gex, 2)},
        {
            "name": "Call wall",
            "value": _r(facts.call_wall),
            "note": _chg(facts.call_wall_oi_change),
        },
        {"name": "Put wall", "value": _r(facts.put_wall), "note": _chg(facts.put_wall_oi_change)},
        {"name": "Max pain", "value": _r(facts.max_pain), "note": _distance(facts)},
        {"name": "PCR (all / near ATM)", "value": f"{_f(facts.pcr)} / {_f(facts.pcr_near)}"},
        {
            "name": "OI change near ATM",
            "value": (
                "n/a"
                if facts.put_oi_change_near is None or facts.call_oi_change_near is None
                else f"PE {facts.put_oi_change_near:+,} · CE {facts.call_oi_change_near:+,}"
            ),
            "note": facts.oi_change_basis,
        },
    ]
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=score,
        label=f"{regime.replace('_', ' ')} · {direction}",
        confidence=round(min(1.0, 0.6 + 0.4 * facts.iv_coverage), 3),
        stale=False,
        data_ts=facts.captured_at,
        items=tuple(items),
        levels=tuple(levels),
        alerts=tuple(alerts),
        payload={
            "regime": regime,
            "expiry": facts.expiry.isoformat(),
            "expiry_day": expiry_day,
            "components": components,
            "weights": weights,
            "pin": pin,
            "iv_coverage": round(facts.iv_coverage, 3),
            "oi_change_basis": facts.oi_change_basis,
            "profile": [
                {
                    "strike": entry.strike,
                    "call_gex": round(entry.call_gex, 4),
                    "put_gex": round(entry.put_gex, 4),
                    "call_oi": entry.call_oi,
                    "put_oi": entry.put_oi,
                }
                for entry in facts.profile
            ],
            "formula": (
                "GEX per strike = gamma x OI (units) x spot^2 x 0.01, calls +, puts -; "
                "flip = spot where net gamma = 0 (±3% grid); score = weighted "
                "(PCR near ATM, OI build-up, wall position, max-pain pull) / 2 x 100"
            ),
            "caveat": "Dealer positioning (long calls, short puts) is an approximation in India.",
        },
    )


def regime_of(facts: ChainFacts, config: GammaConfig) -> str:
    """LONG_GAMMA above the flip with positive net exposure, AT_FLIP within
    ``flip_neutral_pct`` of it, else SHORT_GAMMA. With no flip in range, the
    sign of net exposure decides."""
    if facts.flip is None:
        return "LONG_GAMMA" if facts.net_gex > 0 else "SHORT_GAMMA"
    if abs(facts.spot - facts.flip) / facts.spot * 100 <= config.flip_neutral_pct:
        return "AT_FLIP"
    return "LONG_GAMMA" if facts.spot > facts.flip and facts.net_gex > 0 else "SHORT_GAMMA"


def _pcr_score(pcr: float | None, config: GammaConfig) -> float | None:
    if pcr is None:
        return None
    very_low, low, high, very_high = config.pcr_bands
    if pcr <= very_low:
        return -2.0
    if pcr <= low:
        return -1.0
    if pcr < high:
        return 0.0
    if pcr < very_high:
        return 1.0
    return 2.0


def _build_score(put_change: int | None, call_change: int | None) -> float | None:
    if put_change is None or call_change is None:
        return None
    gross = abs(put_change) + abs(call_change)
    if gross == 0:
        return None
    return (put_change - call_change) / gross * _FULL


def _wall_score(facts: ChainFacts) -> float | None:
    top = facts.call_wall or facts.max_call_oi_strike
    bottom = facts.put_wall or facts.max_put_oi_strike
    if top is None or bottom is None or top <= bottom:
        return None
    step = facts.step or 0.0
    if facts.spot < bottom - step:
        return -1.0  # under the put wall by more than a strike: support gave way
    if facts.spot > top + step:
        return 1.0  # over the call wall: resistance gave way
    position = (facts.spot - bottom) / (top - bottom)
    return max(-_FULL, min(_FULL, (0.5 - position) * 2 * _FULL))


def _pain_score(facts: ChainFacts, config: GammaConfig) -> float | None:
    if not facts.max_pain or not facts.spot:
        return None
    pull = (facts.max_pain - facts.spot) / facts.spot * 100 / config.max_pain_unit_pct
    return max(-_FULL, min(_FULL, pull))


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _f(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def _chg(value: int | None) -> str:
    return "" if value is None else f"OI chg {value:+,}"


def _distance(facts: ChainFacts) -> str:
    if not facts.max_pain:
        return ""
    return f"{(facts.max_pain - facts.spot) / facts.spot * 100:+.2f}% from spot"
