"""Phase 4 adapters: calendar and RSS parsers, the LLM reply validator, participant OI."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from chartnexus.contexts.market_breadth.domain.flows import Participant, Segment
from chartnexus.contexts.market_breadth.domain.open_interest import FutureLegs, OiRow, OptionLegs
from chartnexus.contexts.sitt.domain.events import EventKind, Headline, Impact
from chartnexus.infrastructure.sitt.events.calendar_sources import (
    owner_event,
    parse_forexfactory,
    parse_nse_events,
)
from chartnexus.infrastructure.sitt.events.rss import parse_rss
from chartnexus.infrastructure.sitt.events.scorers import KeywordScorer
from chartnexus.infrastructure.sitt.flows.nse_flows import positions_from

pytestmark = pytest.mark.unit

CURRENCIES = frozenset({"USD", "INR", "JPY"})


def test_forexfactory_keeps_high_and_medium_events_for_watched_currencies() -> None:
    payload = [
        {
            "title": "Non-Farm Employment Change",
            "country": "USD",
            "date": "2026-12-04T08:30:00-05:00",
            "impact": "High",
        },
        {
            "title": "Federal Funds Rate",
            "country": "USD",
            "date": "2026-12-09T14:00:00-05:00",
            "impact": "High",
        },
        {
            "title": "Retail Sales m/m",
            "country": "JPY",
            "date": "2026-12-04T18:50:00-05:00",
            "impact": "Medium",
        },
        {
            "title": "Building Permits",
            "country": "USD",
            "date": "2026-12-04T08:30:00-05:00",
            "impact": "Low",
        },
        {
            "title": "CPI y/y",
            "country": "AUD",
            "date": "2026-12-04T19:30:00-05:00",
            "impact": "High",
        },
        {"title": "Broken", "country": "USD", "date": "not a date", "impact": "High"},
        "garbage",
    ]
    events = parse_forexfactory(payload, CURRENCIES)
    assert [event.title for event in events] == [
        "Non-Farm Employment Change",
        "Federal Funds Rate",
        "Retail Sales m/m",
    ]
    nfp = events[0]
    # 08:30 New York = 19:00 IST the same day.
    assert nfp.day == date(2026, 12, 4)
    assert nfp.impact is Impact.HIGH
    assert nfp.kind is EventKind.MACRO
    assert events[2].day == date(2026, 12, 5)  # 18:50 New York = 05:20 IST next day


def test_forexfactory_rejects_a_non_list() -> None:
    with pytest.raises(ValueError, match="list"):
        parse_forexfactory({"error": "rate limited"}, CURRENCIES)


def test_nse_events_keep_only_results() -> None:
    payload = [
        {"symbol": "HDFCBANK", "purpose": "Financial Results", "date": "16-Jan-2027"},
        {"symbol": "TCS", "purpose": "Dividend", "date": "17-Jan-2027"},
        {"symbol": "", "purpose": "Financial Results", "date": "17-Jan-2027"},
        {"symbol": "INFY", "purpose": "Financial Results/Dividend", "date": "bad"},
    ]
    events = parse_nse_events(payload)
    assert len(events) == 1
    assert events[0].symbol == "HDFCBANK"
    assert events[0].day == date(2027, 1, 16)
    assert events[0].kind is EventKind.RESULTS


def test_owner_events_are_india_and_rbi_is_policy() -> None:
    event = owner_event(date(2027, 2, 6), "RBI MPC decision", Impact.HIGH)
    assert (event.country, event.kind, event.source) == ("IN", EventKind.POLICY, "owner")


RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Markets</title>
<item><title>  Sensex  jumps 500 pts </title><link>https://example.test/a</link>
<pubDate>Fri, 04 Dec 2026 10:15:00 +0530</pubDate></item>
<item><title>No date</title><link>https://example.test/b</link></item>
<item><title></title><link>https://example.test/c</link><pubDate>Fri, 04 Dec 2026 10:15:00 +0530</pubDate></item>
</channel></rss>"""


def test_rss_keeps_dated_titled_items_with_a_stable_key() -> None:
    headlines = parse_rss(RSS, "ET Markets")
    assert len(headlines) == 1
    headline = headlines[0]
    assert headline.title == "Sensex jumps 500 pts"
    assert headline.published_at == datetime(2026, 12, 4, 4, 45, tzinfo=UTC)
    assert headline.key == parse_rss(RSS, "other")[0].key
    assert len(headline.key) == 40


def test_rss_does_not_expand_external_entities() -> None:
    evil = b"""<?xml version="1.0"?>
<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]>
<rss><channel><item><title>&x;</title><link>l</link>
<pubDate>Fri, 04 Dec 2026 10:15:00 +0530</pubDate></item></channel></rss>"""
    with pytest.raises(Exception):  # noqa: B017 - expat refuses the undefined entity
        parse_rss(evil, "x")


def _headline(title: str) -> Headline:
    return Headline(
        key=title, title=title, link="", source="t", published_at=datetime(2026, 12, 4, tzinfo=UTC)
    )


async def test_keyword_scorer_marks_itself() -> None:
    scored = await KeywordScorer().score([_headline("Crude surges")])
    assert (scored[0].impact, scored[0].direction, scored[0].scorer) == (2, 1, "keywords")


def test_participant_oi_maps_fii_index_legs_only() -> None:
    rows = [
        OiRow(
            Participant.FII,
            Segment.INDEX_FUTURES,
            net=-90_000,
            previous_net=-94_000,
            legs=FutureLegs(41_451, 130_657),
        ),
        OiRow(
            Participant.FII,
            Segment.INDEX_OPTIONS,
            net=0,
            previous_net=0,
            legs=OptionLegs(
                call_long=587_271, call_short=600_000, put_long=792_422, put_short=700_000
            ),
        ),
        OiRow(Participant.DII, Segment.INDEX_FUTURES, net=1, previous_net=1, legs=FutureLegs(1, 0)),
        OiRow(Participant.FII, Segment.STOCK_FUTURES, net=1, previous_net=1, legs=FutureLegs(9, 9)),
    ]
    day = positions_from(date(2026, 12, 4), rows)
    assert day is not None
    assert (day.fii_fut_long, day.fii_fut_short) == (41_451, 130_657)
    assert (day.fii_call_long, day.fii_put_short) == (587_271, 700_000)
    assert day.fii_cash is None
    assert positions_from(date(2026, 12, 4), rows[2:]) is None
