"""Module C: Gap Engine → expected open ± range (SPEC §5.C).

Three independent estimates of the open, in % of the previous close:

* **GIFT fair value.** GIFT Nifty trades the near-month future overnight, so
  ``GIFT - (last futures close)`` is the move since the close. The futures
  close comes from SITT's closing chain capture (its ``future``); without it,
  ``prev close + median(GIFT - NIFTY at the close)`` over recent sessions.
  SENSEX has no GIFT contract and borrows NIFTY's % (marked as such).
* **ADR-implied:** HDB, IBN, INFY, WIT moves since the close, weighted by
  their index weights, as a proxy for the index.
* **Macro-implied:** the MPI scaled by ``macro_pct_per_100`` (uncalibrated).

Blended by config weights (a missing estimate's weight is shared out). The
range is the spread of the estimates, never narrower than ±``min_range_pct``.

**Pre-open overrides all of it.** From 09:00 to 09:08 the exchange's
equilibrium price *is* the open; heavyweight equilibrium % x weight shows
which stocks make it.

Gap-bucket odds come from the index's own daily bars: of past gaps in the
same bucket and direction, how many were filled by the close, and how many
closed further in the gap's direction (continuation). "Filled by 10:30"
needs intraday history (Phase 5).
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import pairwise
from typing import Any

from chartnexus.contexts.sitt.domain.config import GapConfig
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.result import Level, LevelKind, ModuleResult

MODULE = "gap"


@dataclass(frozen=True, slots=True)
class GiftEstimate:
    pct: float
    #: How the normal premium was found: "futures close", "basis median" or
    #: "via NIFTY" (SENSEX).
    basis: str
    gift: float | None = None
    premium: float | None = None
    at: datetime | None = None


@dataclass(frozen=True, slots=True)
class PreOpenStock:
    symbol: str
    pct: float
    #: Index weight, percent.
    weight: float


@dataclass(frozen=True, slots=True)
class PreOpen:
    price: float
    at: datetime
    stocks: tuple[PreOpenStock, ...] = ()


@dataclass(frozen=True, slots=True)
class GapInputs:
    gift: GiftEstimate | None = None
    adr_pct: float | None = None
    mpi: float | None = None
    preopen: PreOpen | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)
    #: Session -> gap filled by 10:30, from the 1-minute day records.
    fills_1030: Mapping[date, bool | None] = field(default_factory=dict)


def gift_gap(
    *,
    gift: float,
    prev_close: float,
    futures_close: float | None,
    basis_history: Sequence[float],
    at: datetime | None,
) -> GiftEstimate | None:
    """GIFT's implied gap in % of the previous close, or ``None``."""
    if futures_close is not None:
        premium = futures_close - prev_close
        basis = "futures close"
    elif basis_history:
        premium = statistics.median(basis_history)
        basis = f"basis median ({len(basis_history)} sessions)"
    else:
        return None
    pct = (gift - premium - prev_close) / prev_close * 100
    return GiftEstimate(pct=pct, basis=basis, gift=gift, premium=premium, at=at)


def bucket_of(pct: float, config: GapConfig) -> str:
    size = abs(pct)
    if size <= config.flat_pct:
        return "flat"
    return "moderate" if size <= config.large_pct else "large"


def bucket_odds(
    bars: Sequence[DailyBar],
    pct: float,
    config: GapConfig,
    fills_1030: Mapping[date, bool | None] | None = None,
) -> dict[str, Any]:
    """Past gaps in the same bucket and direction: filled by the close, continued,
    and (from 1-minute records, when given) filled by 10:30."""
    bucket = bucket_of(pct, config)
    up = pct > 0
    samples = filled = continued = 0
    morning_seen = morning_filled = 0
    for previous, bar in pairwise(bars[-(config.stats_sessions + 1) :]):
        if previous.close <= 0:
            continue
        gap = (bar.open - previous.close) / previous.close * 100
        if bucket_of(gap, config) != bucket:
            continue
        if bucket != "flat" and (gap > 0) != up:
            continue
        samples += 1
        if (bar.low <= previous.close) if gap > 0 else (bar.high >= previous.close):
            filled += 1
        if (bar.close > bar.open) if gap > 0 else (bar.close < bar.open):
            continued += 1
        morning = fills_1030.get(bar.day) if fills_1030 else None
        if morning is not None:
            morning_seen += 1
            morning_filled += int(morning)
    return {
        "bucket": bucket,
        "direction": "flat" if bucket == "flat" else ("up" if up else "down"),
        "samples": samples,
        "filled_by_close": round(filled / samples, 3) if samples else None,
        "continuation": round(continued / samples, 3) if samples else None,
        "filled_by_1030": round(morning_filled / morning_seen, 3) if morning_seen else None,
        "samples_1030": morning_seen,
    }


def compute_gap(
    *,
    underlying: str,
    index: DailySeries | None,
    inputs: GapInputs,
    trade_date: date,
    run_slot: str,
    config: GapConfig,
) -> ModuleResult:
    completed = index.before(trade_date) if index else ()
    if not completed:
        return _stale(underlying, trade_date, run_slot, "index history")
    prev_close = completed[-1].close

    estimates: dict[str, float] = {}
    if inputs.gift is not None:
        estimates["gift"] = inputs.gift.pct
    if inputs.adr_pct is not None:
        estimates["adr"] = inputs.adr_pct
    if inputs.mpi is not None:
        estimates["macro"] = inputs.mpi / 100 * config.macro_pct_per_100
    weights = {"gift": config.weight_gift, "adr": config.weight_adr, "macro": config.weight_macro}

    preopen = inputs.preopen
    if preopen is not None:
        pct = (preopen.price - prev_close) / prev_close * 100
        low = high = pct
        basis = "PRE-OPEN"
        confidence = 1.0
    elif estimates:
        used = sum(weights[key] for key in estimates)
        pct = sum(weights[key] * value for key, value in estimates.items()) / used
        spread = (max(estimates.values()) - min(estimates.values())) / 2
        half = max(spread, config.min_range_pct)
        low, high = pct - half, pct + half
        basis = "BLEND"
        # GIFT is the estimate that quotes rather than infers.
        confidence = round(used / sum(weights.values()) * (1.0 if "gift" in estimates else 0.6), 3)
    else:
        return _stale(underlying, trade_date, run_slot, "GIFT, ADR and MPI estimates")

    points = prev_close * pct / 100
    expected = prev_close + points
    bucket = bucket_of(pct, config)
    odds = bucket_odds(completed, pct, config, inputs.fills_1030)
    score = round(max(-100.0, min(100.0, pct / config.full_scale_pct * 100)), 1)
    direction = (
        "GAP UP" if pct > config.flat_pct else "GAP DOWN" if pct < -config.flat_pct else "FLAT"
    )

    items = _items(
        prev_close=prev_close,
        expected=expected,
        points=points,
        pct=pct,
        low=low,
        high=high,
        inputs=inputs,
        estimates=estimates,
        odds=odds,
        bucket=bucket,
    )

    # Only a quoted price (GIFT, or the pre-open) puts the gap on the ladder;
    # ADR and MPI alone are too weak an estimate to draw as levels.
    quoted = preopen is not None or "gift" in estimates
    levels = [Level(expected, "Expected open", LevelKind.PIVOT, MODULE)] if quoted else []
    if quoted and high - low > 2 * config.min_range_pct - 1e-9 and preopen is None:
        levels += [
            Level(prev_close * (1 + high / 100), "Gap range high", LevelKind.BAND, MODULE),
            Level(prev_close * (1 + low / 100), "Gap range low", LevelKind.BAND, MODULE),
        ]
    gift_at = inputs.gift.at if inputs.gift is not None else None
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=score,
        label=f"{direction} {pct:+.2f}% · {basis}",
        confidence=confidence,
        stale=False,
        data_ts=preopen.at if preopen is not None else gift_at,
        items=tuple(items),
        levels=tuple(levels),
        payload={
            "prev_close": prev_close,
            "reference_day": completed[-1].day.isoformat(),
            "pct": pct,
            "points": points,
            "range_pct": [low, high],
            "basis": basis,
            "estimates": estimates,
            "weights": weights,
            "gift": None
            if inputs.gift is None
            else {
                "price": inputs.gift.gift,
                "premium": inputs.gift.premium,
                "basis": inputs.gift.basis,
            },
            "odds": odds,
            "notes": list(inputs.notes),
            "formula": (
                "GIFT gap = (GIFT - premium - prev close) / prev close; premium = "
                "futures close - spot close; blend = weighted mean of GIFT / ADR / MPI "
                "estimates; range = half their spread (min ±0.1%)"
            ),
        },
    )


def _items(
    *,
    prev_close: float,
    expected: float,
    points: float,
    pct: float,
    low: float,
    high: float,
    inputs: GapInputs,
    estimates: dict[str, float],
    odds: dict[str, Any],
    bucket: str,
) -> list[dict[str, Any]]:
    preopen = inputs.preopen
    items: list[dict[str, Any]] = [
        {
            "name": "Expected open",
            "value": round(expected, 1),
            "note": f"{points:+.1f} pts ({pct:+.2f}%)",
        },
        {
            "name": "Range",
            "value": f"{prev_close * (1 + low / 100):,.0f} - {prev_close * (1 + high / 100):,.0f}",
            "note": f"{low:+.2f}% .. {high:+.2f}%",
        },
    ]
    if preopen is not None:
        items.append(
            {
                "name": "Pre-open equilibrium",
                "value": round(preopen.price, 2),
                "note": preopen.at.isoformat(),
            }
        )
        for stock in sorted(preopen.stocks, key=lambda s: -abs(s.pct * s.weight))[:10]:
            items.append(
                {
                    "name": stock.symbol,
                    "value": round(prev_close * stock.weight / 100 * stock.pct / 100, 1),
                    "note": f"{stock.pct:+.2f}% x {stock.weight:.1f}%",
                }
            )
    else:
        labels = {"gift": "GIFT fair value", "adr": "ADR-implied", "macro": "Macro-implied (MPI)"}
        for key, label in labels.items():
            value = estimates.get(key)
            note = ""
            if key == "gift" and inputs.gift is not None:
                note = inputs.gift.basis
            elif key == "macro":
                note = "uncalibrated"
            items.append(
                {
                    "name": label,
                    "value": None if value is None else round(value, 2),
                    "note": note or ("" if value is not None else "unavailable"),
                }
            )
    filled = odds["filled_by_close"]
    if filled is not None:
        items.append(
            {
                "name": f"History ({bucket}, n={odds['samples']})",
                "value": f"fill {filled:.0%} · cont. {odds['continuation']:.0%}",
                "note": ""
                if odds.get("filled_by_1030") is None
                else f"by 10:30 {odds['filled_by_1030']:.0%} (n={odds['samples_1030']})",
            }
        )
    return items


def _stale(underlying: str, trade_date: date, run_slot: str, missing: str) -> ModuleResult:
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
        payload={"missing": missing},
    )
