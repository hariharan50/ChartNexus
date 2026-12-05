"""Module J: Master Bias (SPEC §5.J). A weighted blend of the module scores.

* Weights per module, with a heavier gamma weight on expiry day. Stale or
  missing modules are dropped and the rest renormalised.
* Structure has no score of its own (it gives levels); here it leans by where
  the expected open sits: above the CPR top +50 / below its bottom -50, and
  above the previous value area +50 / below it -50.
* Confidence 1-10: start at 10; -2 when more than two modules disagree with
  the bias's sign; -2 when event risk is HIGH; -1 per stale module; -1 when
  the Day-Type sample is under 50 (or missing). Never below 1.
* Labels: >= +50 STRONG BULL, +15..+50 MILD BULL, within ±15 NEUTRAL, and the
  mirror for bears.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from chartnexus.contexts.sitt.domain.config import BiasConfig
from chartnexus.contexts.sitt.domain.result import ModuleResult

MODULE = "bias"


def structure_lean(
    structure: ModuleResult | None, expected_open: float | None, config: BiasConfig
) -> float | None:
    """-100..+100 from the expected open against the CPR and previous value area."""
    if structure is None or structure.stale or expected_open is None:
        return None
    cpr = structure.payload.get("cpr")
    if not isinstance(cpr, Mapping):
        return None
    score = 0.0
    if expected_open > cpr["tc"]:
        score += config.structure_cpr_points
    elif expected_open < cpr["bc"]:
        score -= config.structure_cpr_points
    profile = structure.payload.get("profile")
    if isinstance(profile, Mapping):
        if expected_open > profile["vah"]:
            score += config.structure_value_points
        elif expected_open < profile["val"]:
            score -= config.structure_value_points
    return max(-100.0, min(100.0, score))


def label_for(score: float, config: BiasConfig) -> str:
    if score >= config.strong:
        return "STRONG BULL"
    if score >= config.mild:
        return "MILD BULL"
    if score <= -config.strong:
        return "STRONG BEAR"
    if score <= -config.mild:
        return "MILD BEAR"
    return "NEUTRAL"


def compute_bias(
    *,
    underlying: str,
    modules: Sequence[ModuleResult],
    expected_open: float | None,
    expiry_day: bool,
    trade_date: date,
    run_slot: str,
    config: BiasConfig,
) -> ModuleResult:
    by_name = {module.module: module for module in modules}
    weights = dict(config.weights_expiry if expiry_day else config.weights_normal)
    scores: dict[str, float | None] = {}
    for name in weights:
        module = by_name.get(name)
        if name == "structure":
            scores[name] = structure_lean(module, expected_open, config)
        else:
            scores[name] = None if module is None or module.stale else module.score
    used = {name: score for name, score in scores.items() if score is not None}
    dropped = [name for name, score in scores.items() if score is None]
    if not used:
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
            payload={"missing": "no module has a score", "dropped": dropped},
        )
    total_weight = sum(weights[name] for name in used)
    components: list[dict[str, Any]] = []
    bias = 0.0
    for name, score in used.items():
        weight = weights[name] / total_weight
        bias += weight * score
        components.append(
            {
                "module": name,
                "score": round(score, 1),
                "weight": round(weight, 3),
                "contribution": round(weight * score, 1),
            }
        )
    bias = round(max(-100.0, min(100.0, bias)), 1)

    penalties: list[str] = []
    confidence = 10
    sign = (bias > 0) - (bias < 0)
    disagree = [n for n, s in used.items() if sign and s and ((s > 0) - (s < 0)) == -sign]
    if len(disagree) > config.disagree_over:
        confidence -= 2
        penalties.append(f"-2: {len(disagree)} modules disagree ({', '.join(disagree)})")
    events = by_name.get("events")
    if events is not None and not events.stale and events.payload.get("risk") == "HIGH":
        confidence -= 2
        penalties.append("-2: event risk HIGH")
    if dropped:
        confidence -= len(dropped)
        penalties.append(f"-{len(dropped)}: stale ({', '.join(dropped)})")
    daytype = by_name.get("daytype")
    sample = daytype.payload.get("sample") if daytype is not None and not daytype.stale else None
    if not isinstance(sample, int) or sample < config.small_sample:
        confidence -= 1
        penalties.append(f"-1: day-type sample {sample or 0} < {config.small_sample}")
    confidence = max(1, confidence)
    label = label_for(bias, config)

    items: list[dict[str, Any]] = [
        {
            "name": c["module"],
            "value": f"{c['score']:+.0f}",
            "note": f"{c['weight']:.0%} -> {c['contribution']:+.1f}",
        }
        for c in sorted(components, key=lambda c: -abs(c["contribution"]))
    ]
    items.append({"name": "Confidence", "value": f"{confidence}/10", "note": "; ".join(penalties)})
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=bias,
        label=f"{label} {bias:+.0f}",
        confidence=confidence / 10,
        stale=False,
        data_ts=None,
        items=tuple(items),
        payload={
            "bias": bias,
            "label": label,
            "confidence": confidence,
            "components": components,
            "dropped": dropped,
            "penalties": penalties,
            "expiry_day": expiry_day,
            "expected_open": expected_open,
            "formula": (
                "Weighted mean of module scores (stale dropped, renormalised); structure leans "
                "by the expected open vs CPR and previous value area. Confidence starts at 10."
            ),
        },
    )
