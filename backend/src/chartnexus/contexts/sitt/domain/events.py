"""Calendar events and scored headlines (SPEC §5.H)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


class Impact(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EventKind(StrEnum):
    MACRO = "macro"  # data releases, central-bank speakers
    POLICY = "policy"  # RBI / FOMC decisions
    RESULTS = "results"  # company board meetings for results
    EXPIRY = "expiry"
    HOLIDAY = "holiday"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    day: date
    title: str
    country: str
    impact: Impact
    kind: EventKind
    #: "forexfactory", "nse", "owner" or "chains".
    source: str
    #: The exact time when known (data releases); ``None`` for day-only events.
    at: datetime | None = None
    #: NSE symbol for results.
    symbol: str | None = None


@dataclass(frozen=True, slots=True)
class Headline:
    key: str  # stable hash of the link (or title)
    title: str
    link: str
    source: str
    published_at: datetime
    #: 0 (noise) .. 3 (market-moving); ``None`` until scored.
    impact: int | None = None
    #: -1 bearish, 0 neutral, +1 bullish for Indian equities.
    direction: int | None = None
    reason: str = ""
    #: "llm" or "keywords".
    scorer: str | None = None
