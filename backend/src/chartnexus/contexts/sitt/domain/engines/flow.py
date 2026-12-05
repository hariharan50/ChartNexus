"""Module G: Flow & Positioning (SPEC §5.G).

Three parts, each -2..+2, weighted and rescaled to -100..+100:

* **FII cash** (40%): the last session's net, on a crore band. Shown with DII,
  5-session sums and the FII streak.
* **FII index futures** (30%): the day change in FII net long contracts. The
  long ratio and net index options are shown with 1-year percentiles; beyond
  the extreme percentile they are flagged as contrarian.
* **Futures build-up** (30%): long build-up +2, short covering +1, neutral 0,
  long unwinding -1, short build-up -2.

Flows are a day late by nature (NSE publishes after the close). Older than
``max_lag_sessions`` before the session ahead and they are stale.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import date
from typing import Any

from chartnexus.contexts.sitt.domain.clock import previous_trading_day
from chartnexus.contexts.sitt.domain.config import FlowConfig
from chartnexus.contexts.sitt.domain.flows import BuildUp, FlowDay
from chartnexus.contexts.sitt.domain.result import Alert, ModuleResult, Severity
from chartnexus.contexts.sitt.domain.scoring import band_score, percentile_rank

MODULE = "flow"
_FULL = 2.0
_BUILDUP_SCORE = {
    "long_buildup": 2,
    "short_covering": 1,
    "neutral": 0,
    "long_unwinding": -1,
    "short_buildup": -2,
}


def compute_flow(
    *,
    underlying: str,
    flows: Sequence[FlowDay],
    buildup: BuildUp | None,
    trade_date: date,
    run_slot: str,
    config: FlowConfig,
    holidays: Collection[date] = frozenset(),
) -> ModuleResult:
    oldest_ok = trade_date
    for _ in range(config.max_lag_sessions):
        oldest_ok = previous_trading_day(oldest_ok, holidays)
    days = sorted(flows, key=lambda day: day.session)
    cash_days = [day for day in days if day.fii_cash is not None]
    oi_days = [day for day in days if day.fii_fut_net is not None]
    last_cash = cash_days[-1] if cash_days and cash_days[-1].session >= oldest_ok else None
    last_oi = oi_days[-1] if oi_days and oi_days[-1].session >= oldest_ok else None
    fresh_buildup = buildup if buildup is not None and buildup.session >= oldest_ok else None

    components: dict[str, float | None] = {
        "cash": None
        if last_cash is None or last_cash.fii_cash is None
        else float(band_score(last_cash.fii_cash, config.cash_band, up_is_bearish=False)),
        "futures": _futures_score(oi_days, last_oi, config),
        "buildup": None
        if fresh_buildup is None
        else float(_BUILDUP_SCORE.get(fresh_buildup.state, 0)),
    }
    weights = {
        "cash": config.weight_cash,
        "futures": config.weight_futures,
        "buildup": config.weight_buildup,
    }
    used = {key: value for key, value in components.items() if value is not None}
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
            payload={
                "missing": f"no FII/DII or build-up data for {oldest_ok.isoformat()} or later"
            },
        )
    total = sum(weights[key] for key in used)
    score = round(sum(weights[key] * value for key, value in used.items()) / total / _FULL * 100, 1)
    tone = "SUPPORTIVE" if score >= 15 else "HOSTILE" if score <= -15 else "MIXED"  # noqa: PLR2004
    cash_note = (
        f"FII cash {last_cash.fii_cash:+,.0f} cr"
        if last_cash is not None and last_cash.fii_cash is not None
        else "FII cash n/a"
    )

    items, alerts, detail = _detail(
        cash_days=cash_days,
        oi_days=oi_days,
        last_cash=last_cash,
        last_oi=last_oi,
        buildup=fresh_buildup,
        config=config,
    )
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=score,
        label=f"{tone} · {cash_note}",
        confidence=round(total / sum(weights.values()), 3),
        stale=False,
        data_ts=fresh_buildup.at if fresh_buildup is not None else None,
        items=tuple(items),
        alerts=tuple(alerts),
        payload={
            "components": components,
            "weights": weights,
            "sessions": {
                "cash": last_cash.session.isoformat() if last_cash else None,
                "oi": last_oi.session.isoformat() if last_oi else None,
                "buildup": fresh_buildup.session.isoformat() if fresh_buildup else None,
            },
            **detail,
            "formula": (
                "cash: FII net crore band; futures: day change in FII net index-futures "
                "contracts band; build-up state; weighted / 2 x 100"
            ),
        },
    )


def _futures_score(
    oi_days: Sequence[FlowDay], last_oi: FlowDay | None, config: FlowConfig
) -> float | None:
    if last_oi is None or last_oi.fii_fut_net is None:
        return None
    before = [day for day in oi_days if day.session < last_oi.session]
    if not before or before[-1].fii_fut_net is None:
        return None
    change = last_oi.fii_fut_net - before[-1].fii_fut_net
    return float(band_score(change, config.futures_band, up_is_bearish=False))


def ordinal(value: float) -> str:
    """91 -> "91st", 12 -> "12th"."""
    number = round(value)
    if 10 <= number % 100 <= 20:  # noqa: PLR2004
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def streak(values: Sequence[float]) -> int:
    """Consecutive sessions with the latest value's sign: +3 = three buying days."""
    if not values or values[-1] == 0:
        return 0
    sign = 1 if values[-1] > 0 else -1
    count = 0
    for value in reversed(values):
        if (value > 0 and sign > 0) or (value < 0 and sign < 0):
            count += 1
        else:
            break
    return sign * count


def _detail(
    *,
    cash_days: Sequence[FlowDay],
    oi_days: Sequence[FlowDay],
    last_cash: FlowDay | None,
    last_oi: FlowDay | None,
    buildup: BuildUp | None,
    config: FlowConfig,
) -> tuple[list[dict[str, Any]], list[Alert], dict[str, Any]]:
    items: list[dict[str, Any]] = []
    alerts: list[Alert] = []
    detail: dict[str, Any] = {}
    if last_cash is not None:
        fii = [day.fii_cash for day in cash_days if day.fii_cash is not None]
        dii = [day.dii_cash for day in cash_days if day.dii_cash is not None]
        run = streak(fii)
        items += [
            {
                "name": "FII cash (cr)",
                "value": round(last_cash.fii_cash or 0, 1),
                "note": last_cash.session.isoformat(),
            },
            {
                "name": "DII cash (cr)",
                "value": None if last_cash.dii_cash is None else round(last_cash.dii_cash, 1),
            },
            {
                "name": "FII / DII 5-day (cr)",
                "value": f"{sum(fii[-5:]):,.0f} / {sum(dii[-5:]):,.0f}",
                "note": f"{min(len(fii), 5)} sessions",
            },
            {
                "name": "FII streak",
                "value": f"{abs(run)} {'buying' if run > 0 else 'selling'}" if run else "-",
            },
        ]
        detail["cash"] = {"fii": fii[-20:], "dii": dii[-20:], "streak": run}
    if last_oi is not None:
        history = [day for day in oi_days if day.session <= last_oi.session][
            -config.percentile_sessions :
        ]
        ratios = [day.fii_long_ratio for day in history if day.fii_long_ratio is not None]
        options = [day.fii_options_net for day in history if day.fii_options_net is not None]
        ratio = last_oi.fii_long_ratio
        option_net = last_oi.fii_options_net
        enough = config.min_percentile_sessions
        ratio_pct = (
            percentile_rank(ratio, ratios[:-1])
            if ratio is not None and len(ratios) - 1 >= enough
            else None
        )
        option_pct = (
            percentile_rank(option_net, options[:-1])
            if option_net is not None and len(options) - 1 >= enough
            else None
        )
        items += [
            {
                "name": "FII index fut long %",
                "value": None if ratio is None else round(ratio * 100, 1),
                "note": f"{ordinal(ratio_pct)} pct ({len(ratios) - 1}d)"
                if ratio_pct is not None
                else f"percentile needs {enough}d (have {len(ratios) - 1})",
            },
            {
                "name": "FII net index options",
                "value": option_net,
                "note": "" if option_pct is None else f"{ordinal(option_pct)} pct",
            },
        ]
        for name, pct in (("FII futures long %", ratio_pct), ("FII net index options", option_pct)):
            if pct is None:
                continue
            if pct >= config.extreme_percentile or pct <= 100 - config.extreme_percentile:
                alerts.append(
                    Alert(
                        "POSITIONING_EXTREME",
                        f"{name} at the {ordinal(pct)} percentile: a contrarian extreme",
                        Severity.INFO,
                    )
                )
        detail["positioning"] = {
            "session": last_oi.session.isoformat(),
            "long_ratio": ratio,
            "long_ratio_percentile": ratio_pct,
            "options_net": option_net,
            "options_percentile": option_pct,
            "history_sessions": len(ratios),
        }
    if buildup is not None:
        items.append(
            {
                "name": "Futures build-up",
                "value": buildup.state.replace("_", " "),
                "note": f"price {buildup.price_pct:+.2f}% · OI {buildup.oi_pct:+.2f}%"
                if buildup.price_pct is not None and buildup.oi_pct is not None
                else "",
            }
        )
    return items, alerts, detail
