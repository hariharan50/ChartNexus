"""Module H: Event Radar (SPEC §5.H) → event risk LOW / MED / HIGH.

Non-directional: no score, never in the Master Bias. HIGH lowers the bias
confidence later (Phase 6) and adds "reduce size / skip the first hour".

For the session ahead (IST):

* **HIGH**: a high-impact release or policy decision during the session
  (09:00-15:30 IST), or an RBI / India policy event that day.
* **MED**: a high-impact event after the close the same day (overnight
  risk), any medium-impact event in the session, expiry day, results from a
  heavyweight, or a market-moving headline (impact 3) in the last hours.
* **LOW** otherwise.

Headline bias (mean of impact x direction over the top headlines) is shown
for context only.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from chartnexus.contexts.sitt.domain.config import IST, EventConfig
from chartnexus.contexts.sitt.domain.events import (
    CalendarEvent,
    EventKind,
    Headline,
    Impact,
)
from chartnexus.contexts.sitt.domain.result import Alert, ModuleResult, Severity

MODULE = "events"
_SESSION_START = time(9, 0)
_SESSION_END = time(15, 30)
_MARKET_MOVING = 3


def compute_events(
    *,
    underlying: str,
    events: Sequence[CalendarEvent],
    headlines: Sequence[Headline],
    expiry: date | None,
    heavyweights: Collection[str],
    calendar_ok: bool,
    trade_date: date,
    run_slot: str,
    now: datetime,
    config: EventConfig,
) -> ModuleResult:
    session = list(events)
    if expiry == trade_date:
        session.append(
            CalendarEvent(
                day=trade_date,
                title=f"{underlying} weekly expiry",
                country="IN",
                impact=Impact.MEDIUM,
                kind=EventKind.EXPIRY,
                source="chains",
            )
        )
    today = sorted((event for event in session if event.day == trade_date), key=_order)
    reasons_high: list[str] = []
    reasons_med: list[str] = []
    for event in today:
        during = event.at is None or _in_session(event.at)
        label = _describe(event)
        if event.kind is EventKind.RESULTS:
            if event.symbol in heavyweights:
                reasons_med.append(label)
            continue
        if event.impact is Impact.HIGH and (during or event.country == "IN"):
            reasons_high.append(label)
        elif (
            event.impact is Impact.HIGH
            or (event.impact is Impact.MEDIUM and during)
            or event.kind is EventKind.EXPIRY
        ):
            reasons_med.append(label)

    recent = [
        headline
        for headline in headlines
        if headline.impact is not None
        and now - headline.published_at <= timedelta(hours=config.headline_hours)
    ]
    top = sorted(recent, key=lambda h: (-(h.impact or 0), -h.published_at.timestamp()))[
        : config.top_headlines
    ]
    moving = [h for h in top if (h.impact or 0) >= _MARKET_MOVING]
    if moving:
        reasons_med.append(f"{len(moving)} market-moving headline(s)")
    bias = sum((h.impact or 0) * (h.direction or 0) for h in top) / len(top) if top else None

    risk = "HIGH" if reasons_high else "MED" if reasons_med else "LOW"
    alerts = (
        [
            Alert(
                "EVENT_RISK_HIGH",
                "Event risk HIGH: reduce size / skip the first hour",
                Severity.WARNING,
            )
        ]
        if risk == "HIGH"
        else []
    )
    upcoming = sorted(
        (
            event
            for event in events
            if trade_date < event.day <= trade_date + timedelta(days=config.horizon_days)
            and (event.impact is Impact.HIGH or event.symbol in heavyweights)
        ),
        key=_order,
    )[:8]

    items: list[dict[str, Any]] = [
        {
            "name": _time_label(event),
            "value": event.title,
            "note": f"{event.country} · {event.impact.value}",
        }
        for event in today
        if event.kind is not EventKind.RESULTS or event.symbol in heavyweights
    ][:10]
    if not items:
        items.append({"name": "Session", "value": "No scheduled events", "note": ""})
    for headline in top:
        items.append(
            {
                "name": f"News {headline.impact}/3",
                "value": headline.title,
                "note": _direction(headline.direction),
            }
        )

    return ModuleResult(
        module=MODULE,
        trade_date=trade_date,
        run_slot=run_slot,
        underlying=underlying,
        score=None,
        label=f"EVENT RISK {risk}",
        confidence=1.0 if calendar_ok else 0.5,
        stale=False,
        data_ts=max((h.published_at for h in top), default=None),
        items=tuple(items),
        alerts=tuple(alerts),
        payload={
            "risk": risk,
            "reasons": {"high": reasons_high, "med": reasons_med},
            "session_events": [_event(event) for event in today],
            "upcoming": [_event(event) for event in upcoming],
            "headlines": [
                {
                    "title": h.title,
                    "link": h.link,
                    "source": h.source,
                    "published_at": h.published_at.isoformat(),
                    "impact": h.impact,
                    "direction": h.direction,
                    "reason": h.reason,
                    "scorer": h.scorer,
                }
                for h in top
            ],
            "headline_bias": None if bias is None else round(bias, 2),
            "calendar_ok": calendar_ok,
            "pending": ["India macro calendar is owner-maintained (chartnexus-sitt events add)"],
        },
    )


def _in_session(moment: datetime) -> bool:
    local = moment.astimezone(IST).time()
    return _SESSION_START <= local <= _SESSION_END


def _order(event: CalendarEvent) -> tuple[date, str, str]:
    stamp = event.at.astimezone(IST).strftime("%H:%M") if event.at else "00:00"
    return (event.day, stamp, event.title)


def _time_label(event: CalendarEvent) -> str:
    if event.at is None:
        return "All day" if event.kind is not EventKind.RESULTS else "Results"
    return event.at.astimezone(IST).strftime("%H:%M IST")


def _describe(event: CalendarEvent) -> str:
    return f"{_time_label(event)} {event.country} {event.title}"


def _direction(direction: int | None) -> str:
    return {1: "bullish", -1: "bearish", 0: "neutral"}.get(direction or 0, "neutral")


def _event(event: CalendarEvent) -> dict[str, Any]:
    return {
        "day": event.day.isoformat(),
        "at": event.at.isoformat() if event.at else None,
        "title": event.title,
        "country": event.country,
        "impact": event.impact.value,
        "kind": event.kind.value,
        "source": event.source,
        "symbol": event.symbol,
    }
