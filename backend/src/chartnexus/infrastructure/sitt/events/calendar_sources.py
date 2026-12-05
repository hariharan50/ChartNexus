"""Calendar sources for the Event Radar.

* ``ForexFactoryCalendar``: the public weekly JSON export (this week and
  next), high- and medium-impact releases for the configured currencies.
  Polled at most every 6 hours by the use case, as the feed asks.
* ``NseResultsCalendar``: NSE's corporate event calendar (board meetings
  for results). Best effort: NSE's ``www`` API often answers with a redirect
  or an empty body to non-browser clients, which is treated as unavailable.

Errors are rebuilt without URLs and with the exception type only.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any, Final

import httpx

from chartnexus.contexts.sitt.domain.config import IST
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.events import CalendarEvent, EventKind, Impact
from chartnexus.infrastructure.breadth.nse.participant_files import BROWSER_HEADERS

FF_URLS: Final = (
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
)
NSE_EVENTS_URL: Final = "https://www.nseindia.com/api/event-calendar"
_UA: Final = {"User-Agent": "Mozilla/5.0 (compatible; ChartNexus/1.0)"}
_IMPACT: Final = {"high": Impact.HIGH, "medium": Impact.MEDIUM}
_POLICY_WORDS: Final = (
    "rate decision",
    "fomc",
    "monetary policy",
    "statement",
    "rate statement",
    "cash rate",
    "policy rate",
)


class ForexFactoryCalendar:
    def __init__(
        self, http: httpx.AsyncClient, *, currencies: Sequence[str], timeout: float = 15.0
    ) -> None:
        self._http = http
        self._currencies = frozenset(currencies)
        self._timeout = timeout

    @property
    def name(self) -> str:
        return "forexfactory"

    async def fetch(self) -> list[CalendarEvent]:
        events: list[CalendarEvent] = []
        answered = 0
        for url in FF_URLS:
            try:
                response = await self._http.get(url, headers=_UA, timeout=self._timeout)
            except httpx.HTTPError as exc:
                raise SourceUnavailableError(f"calendar: {type(exc).__name__}") from None
            if response.status_code != httpx.codes.OK:
                # Next week's file is published late in the week; a 404 is normal.
                continue
            answered += 1
            try:
                events += parse_forexfactory(response.json(), self._currencies)
            except ValueError:
                raise SourceUnavailableError("calendar: unreadable payload") from None
        if not answered:
            raise SourceUnavailableError("calendar: no week answered")
        return events


def parse_forexfactory(payload: Any, currencies: frozenset[str]) -> list[CalendarEvent]:
    if not isinstance(payload, list):
        raise ValueError("expected a list")
    out: list[CalendarEvent] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        impact = _IMPACT.get(str(row.get("impact", "")).lower())
        country = str(row.get("country", ""))
        title = str(row.get("title", "")).strip()
        if impact is None or country not in currencies or not title:
            continue
        try:
            at = datetime.fromisoformat(str(row["date"]))
        except (KeyError, ValueError):
            continue
        lowered = title.lower()
        kind = (
            EventKind.POLICY if any(word in lowered for word in _POLICY_WORDS) else EventKind.MACRO
        )
        out.append(
            CalendarEvent(
                day=at.astimezone(IST).date(),
                title=title,
                country=country,
                impact=impact,
                kind=kind,
                source="forexfactory",
                at=at,
            )
        )
    return out


class NseResultsCalendar:
    def __init__(self, http: httpx.AsyncClient, *, timeout: float = 15.0) -> None:
        self._http = http
        self._timeout = timeout

    @property
    def name(self) -> str:
        return "nse"

    async def fetch(self) -> list[CalendarEvent]:
        try:
            response = await self._http.get(
                NSE_EVENTS_URL,
                headers=BROWSER_HEADERS,
                timeout=self._timeout,
                follow_redirects=True,
            )
            payload = response.json() if response.status_code == httpx.codes.OK else None
        except (httpx.HTTPError, ValueError):
            payload = None
        if not isinstance(payload, list):
            raise SourceUnavailableError(
                "nse events: no JSON answer (NSE blocks non-browser clients)"
            )
        return parse_nse_events(payload)


def parse_nse_events(payload: list[Any]) -> list[CalendarEvent]:
    out: list[CalendarEvent] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        purpose = str(row.get("purpose", ""))
        if "result" not in purpose.lower():
            continue
        try:
            day = datetime.strptime(str(row.get("date", "")), "%d-%b-%Y").replace(tzinfo=IST).date()
        except ValueError:
            continue
        symbol = str(row.get("symbol", "")).strip()
        if not symbol:
            continue
        out.append(
            CalendarEvent(
                day=day,
                title=f"{symbol} results",
                country="IN",
                impact=Impact.MEDIUM,
                kind=EventKind.RESULTS,
                source="nse",
                symbol=symbol,
            )
        )
    return out


def owner_event(
    day: date, title: str, impact: Impact, *, at: datetime | None = None
) -> CalendarEvent:
    """An India event the owner adds by hand (RBI, CPI, GDP): there is no free feed."""
    kind = (
        EventKind.POLICY if "rbi" in title.lower() or "policy" in title.lower() else EventKind.MACRO
    )
    return CalendarEvent(
        day=day, title=title, country="IN", impact=impact, kind=kind, source="owner", at=at
    )
