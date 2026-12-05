"""Module A: Global Pulse → Global Risk Score (SPEC §5.A), -100 risk-off … +100 risk-on.

Every input is its move since India's previous 15:30 IST close (what the
world did while India was shut). Groups score -2..+2 on their own % bands:

* US cash (S&P 500, Nasdaq), US futures (ES, NQ), Asia (Nikkei, Kospi, Hang
  Seng): the mean move of the fresh members.
* ADRs (HDB, IBN, INFY, WIT): weighted by each stock's NIFTY 50 weight.
* Gold scores the other way (a bid for gold is risk-off); copper and HK tech
  the usual way.
* US VIX: +2 calm and falling (< 15), -2 stressed and rising (> 20), with the
  level alone worth ±1.

Weighted (SPEC weights), stale groups dropped and the rest renormalised, then
rescaled so a full ±2 is ±100. Confidence is the share of weight that was fresh.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from chartnexus.contexts.sitt.domain.config import (
    INDICATORS_BY_KEY,
    GlobalConfig,
    GlobalGroup,
)
from chartnexus.contexts.sitt.domain.readings import MacroReading, stale_at
from chartnexus.contexts.sitt.domain.result import Alert, ModuleResult, Severity
from chartnexus.contexts.sitt.domain.scoring import band_score, rescale

MODULE = "global"
_FULL = 2.0


def compute_global(
    *,
    readings: Mapping[str, MacroReading],
    adr_weights: Mapping[str, float],
    trade_date: date,
    run_slot: str,
    now: datetime,
    config: GlobalConfig,
) -> ModuleResult:
    fresh = {
        key: reading.chg_since_close
        for key, reading in readings.items()
        if key in INDICATORS_BY_KEY
        and reading.chg_since_close is not None
        and not stale_at(reading, INDICATORS_BY_KEY[key], now)
    }

    rows: list[dict[str, Any]] = []
    weighted = 0.0
    used = 0.0
    total = sum(group.weight for group in config.groups) + config.vix_weight
    for group in config.groups:
        move = _group_move(group, fresh, adr_weights)
        group_score = (
            None
            if move is None
            else band_score(move, group.band, up_is_bearish=not group.up_is_risk_on)
        )
        rows.append(
            {
                "name": group.name,
                "value": None if move is None else round(move, 2),
                "score": group_score,
                "weight": group.weight,
                "members": [key for key in group.keys if key in fresh],
            }
        )
        if group_score is not None:
            weighted += group.weight * group_score
            used += group.weight

    vix = readings.get("USVIX")
    vix_fresh = vix is not None and not stale_at(vix, INDICATORS_BY_KEY["USVIX"], now)
    vix_score = _vix_score(vix, config) if vix_fresh and vix is not None else None
    rows.append(
        {
            "name": "US VIX",
            "value": None if not vix_fresh or vix is None else round(vix.value, 2),
            "score": vix_score,
            "weight": config.vix_weight,
            "members": ["USVIX"] if vix_fresh else [],
        }
    )
    if vix_score is not None:
        weighted += config.vix_weight * vix_score
        used += config.vix_weight

    if not used:
        return ModuleResult(
            module=MODULE,
            trade_date=trade_date,
            run_slot=run_slot,
            underlying="ALL",
            score=None,
            label="STALE",
            confidence=0.0,
            stale=True,
            data_ts=None,
            items=tuple(rows),
            payload={"missing": "no fresh global market reading"},
        )

    score = round(rescale(weighted / used, _FULL), 1)
    label = (
        "STRONG RISK-ON"
        if score >= config.strong
        else "RISK-ON"
        if score >= config.mild
        else "STRONG RISK-OFF"
        if score <= -config.strong
        else "RISK-OFF"
        if score <= -config.mild
        else "NEUTRAL"
    )
    stamps = [readings[key].data_ts for key in fresh if key in readings]
    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying="ALL",
        score=score,
        label=label,
        confidence=round(used / total, 3),
        stale=False,
        data_ts=max(stamps) if stamps else None,
        items=tuple(rows),
        alerts=tuple(_alerts(fresh, vix if vix_fresh else None, config)),
        payload={
            "fresh_weight": round(used / total, 3),
            "formula": (
                "group move since India's 15:30 close -> -2..+2 band; "
                "score = sum(weight x score) / fresh weight / 2 x 100"
            ),
        },
    )


def _group_move(
    group: GlobalGroup, fresh: Mapping[str, float], adr_weights: Mapping[str, float]
) -> float | None:
    members = [key for key in group.keys if key in fresh]
    if not members:
        return None
    if all(key in adr_weights for key in members):
        weights = {key: adr_weights[key] for key in members}
        total = sum(weights.values())
        if total > 0:
            return sum(fresh[key] * weights[key] for key in members) / total
    return sum(fresh[key] for key in members) / len(members)


def _vix_score(vix: MacroReading, config: GlobalConfig) -> int:
    falling = vix.chg_since_close is not None and vix.chg_since_close < 0
    rising = vix.chg_since_close is not None and vix.chg_since_close > 0
    if vix.value < config.vix_calm:
        return 2 if falling else 1
    if vix.value > config.vix_stressed:
        return -2 if rising else -1
    return 1 if falling else -1 if rising else 0


def _alerts(
    fresh: Mapping[str, float], vix: MacroReading | None, config: GlobalConfig
) -> list[Alert]:
    alerts: list[Alert] = []
    if vix is not None and vix.value > config.vix_alert:
        alerts.append(
            Alert(
                "US_VIX_HIGH", f"US VIX {vix.value:.1f} > {config.vix_alert:.0f}", Severity.WARNING
            )
        )
    es = fresh.get("ES")
    if es is not None and es < config.es_alert_pct:
        alerts.append(Alert("ES_SELLOFF", f"S&P futures {es:+.2f}% overnight", Severity.WARNING))
    nikkei = fresh.get("NIKKEI")
    if nikkei is not None and nikkei < config.nikkei_alert_pct:
        alerts.append(
            Alert("NIKKEI_DROP", f"Nikkei {nikkei:+.2f}%: possible carry unwind", Severity.WARNING)
        )
    return alerts
