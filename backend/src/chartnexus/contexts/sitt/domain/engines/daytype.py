"""Module I: Day-Type Predictor (SPEC §5.I). No AI: counting matched days.

Each past session is described by what was known before its open: the gap
bucket and direction, the India VIX bucket, the CPR width, the previous
session's profile shape and whether it was an expiry. The session ahead is
described the same way (its gap is the Gap Engine's estimate) and matched:

1. exactly on every feature;
2. with fewer than ``min_matches`` days, features are dropped in a fixed
   order (expiry, shape, CPR, VIX), keeping the gap;
3. still short: the ``knn`` nearest days on gap %, VIX and CPR width.

The answer is a set of frequencies among the matched days: P(trend / range /
trap / other), P(gap filled by 10:30), P(up close), the median range and the
sample size. Gamma regime, MPI, Global Risk and event risk are not matched
on: there is no history of them yet (the journal starts it in Phase 8).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from chartnexus.contexts.sitt.domain.config import DayTypeConfig, GapConfig, LevelConfig
from chartnexus.contexts.sitt.domain.engines.gap import bucket_of
from chartnexus.contexts.sitt.domain.intraday import DayLabel, DayRecord, Shape
from chartnexus.contexts.sitt.domain.result import ModuleResult

MODULE = "daytype"
#: Feature names, in the order they are relaxed (the gap is never dropped).
RELAX_ORDER = ("expiry", "shape", "cpr", "vix")


@dataclass(frozen=True, slots=True)
class DayFeatures:
    gap_pct: float | None
    vix: float | None
    cpr_width_pct: float | None
    prev_shape: Shape | None
    expiry: bool


def features_of(records: Sequence[DayRecord]) -> list[tuple[DayRecord, DayFeatures]]:
    """Every record after the first, with the features known before its open."""
    ordered = sorted(records, key=lambda r: r.day)
    return [
        (
            record,
            DayFeatures(
                gap_pct=record.gap_pct,
                vix=record.prev_vix,
                cpr_width_pct=record.cpr_width_pct,
                prev_shape=ordered[i - 1].shape,
                expiry=record.expiry,
            ),
        )
        for i, record in enumerate(ordered)
        if i > 0
    ]


def _keys(
    features: DayFeatures, *, gap: GapConfig, levels: LevelConfig, config: DayTypeConfig
) -> dict[str, str | None]:
    gap_key = None
    if features.gap_pct is not None:
        bucket = bucket_of(features.gap_pct, gap)
        gap_key = (
            bucket if bucket == "flat" else f"{bucket}-{'up' if features.gap_pct > 0 else 'down'}"
        )
    vix_key = None
    if features.vix is not None:
        vix_key = (
            "low"
            if features.vix < config.vix_low
            else "high"
            if features.vix > config.vix_high
            else "mid"
        )
    cpr_key = None
    if features.cpr_width_pct is not None:
        cpr_key = (
            "NARROW"
            if features.cpr_width_pct <= levels.cpr_narrow_pct
            else "WIDE"
            if features.cpr_width_pct >= levels.cpr_wide_pct
            else "NORMAL"
        )
    return {
        "gap": gap_key,
        "vix": vix_key,
        "cpr": cpr_key,
        "shape": features.prev_shape.value if features.prev_shape else None,
        "expiry": "yes" if features.expiry else "no",
    }


def compute_daytype(
    *,
    underlying: str,
    records: Sequence[DayRecord],
    today: DayFeatures,
    trade_date: date,
    run_slot: str,
    config: DayTypeConfig,
    gap: GapConfig,
    levels: LevelConfig,
) -> ModuleResult:
    history = [(r, f) for r, f in features_of(records) if r.day < trade_date]
    if len(history) < config.min_matches:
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
            payload={
                "missing": f"1-minute history: {len(history)} sessions, needs {config.min_matches}"
                " (run chartnexus-sitt backfill-bars)",
            },
        )

    def keys(f: DayFeatures) -> dict[str, str | None]:
        return _keys(f, gap=gap, levels=levels, config=config)

    target = keys(today)
    active = [name for name in ("gap", *reversed(RELAX_ORDER)) if target[name] is not None]
    relaxed: list[str] = [name for name in ("gap", *RELAX_ORDER) if target[name] is None]
    matched = _exact(history, target, active, keys)
    for name in RELAX_ORDER:
        if len(matched) >= config.min_matches or name not in active:
            continue
        active.remove(name)
        relaxed.append(name)
        matched = _exact(history, target, active, keys)
    method = "exact" if not relaxed else "relaxed"
    if len(matched) < config.min_matches:
        matched = _nearest(history, today, config.knn)
        method = "k-NN"

    days = [record for record, _ in matched]
    n = len(days)
    counts = {label: sum(1 for d in days if d.label is label) for label in DayLabel}
    probs = {label.value: round(counts[label] / n, 3) for label in DayLabel}
    gap_days = [d for d in days if d.filled_1030 is not None]
    p_fill = (
        round(sum(1 for d in gap_days if d.filled_1030) / len(gap_days), 3) if gap_days else None
    )
    p_up = round(sum(1 for d in days if d.up_close) / n, 3)
    median_range = round(statistics.median(d.range_pct for d in days), 2)
    top = max(DayLabel, key=lambda label: counts[label])
    confidence = round(
        min(1.0, n / 50) * (1.0 if method == "exact" else 0.8 if method == "relaxed" else 0.6), 3
    )

    items: list[dict[str, Any]] = [
        {"name": "Trend", "value": f"{probs['trend']:.0%}"},
        {"name": "Range", "value": f"{probs['range']:.0%}"},
        {"name": "Trap", "value": f"{probs['trap']:.0%}"},
        {"name": "Other", "value": f"{probs['other']:.0%}"},
        {
            "name": "Gap filled by 10:30",
            "value": "-" if p_fill is None else f"{p_fill:.0%}",
            "note": f"{len(gap_days)} gap days",
        },
        {"name": "Up close", "value": f"{p_up:.0%}"},
        {"name": "Median range", "value": f"{median_range:.2f}%"},
        {
            "name": "Matched",
            "value": n,
            "note": method + (f" (dropped {', '.join(relaxed)})" if relaxed else ""),
        },
    ]
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=None,
        label=f"{top.value.upper()} {probs[top.value]:.0%} · n={n}",
        confidence=confidence,
        stale=False,
        data_ts=None,
        items=tuple(items),
        payload={
            "probabilities": probs,
            "p_gap_fill_1030": p_fill,
            "p_up_close": p_up,
            "median_range_pct": median_range,
            "sample": n,
            "method": method,
            "relaxed": relaxed,
            "features": target,
            "history_sessions": len(history),
            "matched_dates": [d.day.isoformat() for d in sorted(days, key=lambda d: d.day)[-10:]],
            "formula": (
                "Labels: TRAP breaks the first hour one way and closes beyond the other side; "
                "TREND closes in the outer 20% with range > 1 sigma (VIX-implied); RANGE "
                "range < 1 sigma closing in the middle 60%. Match exact, relax "
                "expiry > shape > CPR > VIX, then k-NN."
            ),
        },
    )


def _exact(
    history: Sequence[tuple[DayRecord, DayFeatures]],
    target: dict[str, str | None],
    active: Sequence[str],
    keys: Any,
) -> list[tuple[DayRecord, DayFeatures]]:
    out = []
    for record, features in history:
        mine = keys(features)
        if all(mine[name] == target[name] for name in active):
            out.append((record, features))
    return out


def _nearest(
    history: Sequence[tuple[DayRecord, DayFeatures]], today: DayFeatures, k: int
) -> list[tuple[DayRecord, DayFeatures]]:
    """k nearest on standardised gap %, VIX and CPR width (missing ones ignored)."""
    dims = [
        ("gap_pct", today.gap_pct),
        ("vix", today.vix),
        ("cpr_width_pct", today.cpr_width_pct),
    ]
    scales: dict[str, float] = {}
    for name, value in dims:
        if value is None:
            continue
        values = [getattr(f, name) for _, f in history if getattr(f, name) is not None]
        scales[name] = statistics.pstdev(values) if len(values) > 1 else 0.0

    def distance(features: DayFeatures) -> float:
        total = 0.0
        for name, value in dims:
            scale = scales.get(name)
            other = getattr(features, name)
            if value is None or not scale:
                continue
            if other is None:
                total += 9.0  # missing: three standard deviations away
                continue
            total += ((value - other) / scale) ** 2
        return math.sqrt(total)

    return sorted(history, key=lambda item: (distance(item[1]), -item[0].day.toordinal()))[:k]
