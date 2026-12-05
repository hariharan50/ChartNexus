"""Module F: levels from the previous day's and week's OHLC and its profile.

* CPR: ``P = (H+L+C)/3``, ``BC = (H+L)/2``, ``TC = 2P - BC`` (ordered so
  TC >= BC). Width as % of P → NARROW / NORMAL / WIDE.
* Classic floor pivots R1-R3 / S1-S3.
* PDH / PDL / PDC and the previous week's high / low.

* From 1-minute bars (Phase 5): the previous session's time-at-price profile
  (POC, VAH / VAL, shape P / b / D / TREND) and naked POCs from the last 10
  sessions. Without stored bars these are simply absent.

Not directional: no score.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from chartnexus.contexts.sitt.domain.config import LevelConfig
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.intraday import DayRecord, naked_pocs
from chartnexus.contexts.sitt.domain.result import Level, LevelKind, ModuleResult

MODULE = "structure"


def compute_structure(
    *,
    underlying: str,
    index: DailySeries | None,
    trade_date: date,
    run_slot: str,
    config: LevelConfig,
    records: Sequence[DayRecord] = (),
    naked_lookback: int = 10,
) -> ModuleResult:
    completed = index.before(trade_date) if index else ()
    if not completed:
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
            payload={"missing": "index history"},
        )
    prev = completed[-1]
    h, low, c = prev.high, prev.low, prev.close
    pivot = (h + low + c) / 3
    bc = (h + low) / 2
    tc = 2 * pivot - bc
    top, bottom = max(tc, bc), min(tc, bc)
    width_pct = (top - bottom) / pivot * 100 if pivot else 0.0
    width = (
        "NARROW"
        if width_pct <= config.cpr_narrow_pct
        else "WIDE"
        if width_pct >= config.cpr_wide_pct
        else "NORMAL"
    )
    span = h - low
    pivots = {
        "R3": h + 2 * (pivot - low),
        "R2": pivot + span,
        "R1": 2 * pivot - low,
        "S1": 2 * pivot - h,
        "S2": pivot - span,
        "S3": low - 2 * (h - pivot),
    }

    levels: list[Level] = [
        Level(top, "CPR TC", LevelKind.PIVOT, MODULE),
        Level(pivot, "CPR P", LevelKind.PIVOT, MODULE),
        Level(bottom, "CPR BC", LevelKind.PIVOT, MODULE),
        Level(h, "PDH", LevelKind.RESISTANCE, MODULE),
        Level(low, "PDL", LevelKind.SUPPORT, MODULE),
        Level(c, "PDC", LevelKind.PIVOT, MODULE),
        *(
            Level(
                price, name, LevelKind.RESISTANCE if name[0] == "R" else LevelKind.SUPPORT, MODULE
            )
            for name, price in pivots.items()
        ),
    ]
    week = previous_week(completed, trade_date)
    if week:
        levels.append(Level(max(b.high for b in week), "PWH", LevelKind.RESISTANCE, MODULE))
        levels.append(Level(min(b.low for b in week), "PWL", LevelKind.SUPPORT, MODULE))

    profile_items, profile_payload = _profile(
        [r for r in records if r.day < trade_date], prev.day, naked_lookback, levels
    )

    relation = _cpr_relation(completed, top, bottom)
    items: list[dict[str, Any]] = [
        {
            "name": "CPR",
            "value": f"{bottom:.1f} - {top:.1f}",
            "note": f"{width} ({width_pct:.2f}%)",
        },
        {"name": "vs previous CPR", "value": relation},
        {"name": "PDH / PDL", "value": f"{h:.1f} / {low:.1f}"},
        {"name": "PDC", "value": round(c, 2)},
        *profile_items,
    ]
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=None,
        label=f"CPR {width}",
        confidence=1.0,
        stale=False,
        data_ts=None,
        items=tuple(items),
        levels=tuple(levels),
        payload={
            "previous_day": {
                "day": prev.day.isoformat(),
                "open": prev.open,
                "high": h,
                "low": low,
                "close": c,
            },
            "cpr": {"tc": top, "p": pivot, "bc": bottom, "width_pct": width_pct, "width": width},
            "pivots": pivots,
            "relation": relation,
            "formula": "P=(H+L+C)/3, BC=(H+L)/2, TC=2P-BC; R1=2P-L, S1=2P-H, R2=P+(H-L), "
            "S2=P-(H-L), R3=H+2(P-L), S3=L-2(H-P)",
            "profile": profile_payload,
        },
    )


def previous_week(bars: tuple[DailyBar, ...], trade_date: date) -> list[DailyBar]:
    """Bars of the ISO week before ``trade_date``'s week."""
    monday = trade_date - timedelta(days=trade_date.weekday())
    start = monday - timedelta(days=7)
    return [bar for bar in bars if start <= bar.day < monday]


def _cpr_relation(completed: tuple[DailyBar, ...], top: float, bottom: float) -> str:
    """Today's CPR against the one built a day earlier: higher, lower or overlapping value."""
    if len(completed) < 2:  # noqa: PLR2004 - needs the day before as well
        return "UNKNOWN"
    before = completed[-2]
    p = (before.high + before.low + before.close) / 3
    bc = (before.high + before.low) / 2
    tc = 2 * p - bc
    old_top, old_bottom = max(tc, bc), min(tc, bc)
    if bottom > old_top:
        return "HIGHER VALUE"
    if top < old_bottom:
        return "LOWER VALUE"
    return "OVERLAPPING"


def _profile(
    records: Sequence[DayRecord], prev_day: date, lookback: int, levels: list[Level]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Previous-session profile rows and levels; appends to ``levels``."""
    ordered = sorted(records, key=lambda r: r.day)
    if not ordered or ordered[-1].day != prev_day:
        return [], None
    last = ordered[-1]
    levels += [
        Level(last.poc, "POC", LevelKind.PIVOT, MODULE),
        Level(last.vah, "VAH", LevelKind.RESISTANCE, MODULE),
        Level(last.val, "VAL", LevelKind.SUPPORT, MODULE),
    ]
    naked = naked_pocs(ordered, lookback)
    for record in naked:
        levels.append(
            Level(record.poc, f"nPOC {record.day.strftime('%d %b')}", LevelKind.PIVOT, MODULE)
        )
    items: list[dict[str, Any]] = [
        {
            "name": "POC / value area",
            "value": f"{last.poc:.1f}  ({last.val:.1f} - {last.vah:.1f})",
            "note": f"shape {last.shape.value}",
        },
        {
            "name": "Previous day",
            "value": last.label.value.upper(),
            "note": f"range {last.range_pct:.2f}%",
        },
    ]
    if naked:
        items.append(
            {
                "name": "Naked POCs",
                "value": ", ".join(f"{r.poc:.0f}" for r in naked),
                "note": f"last {lookback} sessions",
            }
        )
    payload = {
        "day": last.day.isoformat(),
        "poc": last.poc,
        "vah": last.vah,
        "val": last.val,
        "shape": last.shape.value,
        "label": last.label.value,
        "ib": [last.ib_low, last.ib_high],
        "naked_pocs": [{"day": r.day.isoformat(), "poc": r.poc} for r in naked],
    }
    return items, payload
