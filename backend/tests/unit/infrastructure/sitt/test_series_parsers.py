"""Yahoo chart and FRED CSV parsing, including the shapes that must fail soft."""

from __future__ import annotations

import json
from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest

from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.infrastructure.sitt.macro.fred_series import parse_csv
from chartnexus.infrastructure.sitt.macro.yahoo_series import parse_chart, parse_daily

pytestmark = pytest.mark.unit

#: A real captured Yahoo chart response, shared with the GIA parser tests.
GSPC = Path(__file__).parents[2] / "contexts" / "global_markets" / "gspc_chart.json"


def test_a_real_yahoo_payload_parses_oldest_first_without_nulls() -> None:
    points = parse_chart(json.loads(GSPC.read_text(encoding="utf-8")), key="SPX")
    assert points
    assert all(a.at < b.at for a, b in pairwise(points))


def test_nulls_are_dropped() -> None:
    body = {
        "chart": {
            "result": [
                {
                    "timestamp": [1, 2, 3],
                    "indicators": {"quote": [{"close": [10.0, None, 12.0]}]},
                }
            ],
            "error": None,
        }
    }
    assert [p.value for p in parse_chart(body, key="X")] == [10.0, 12.0]


@pytest.mark.parametrize(
    "body",
    [
        {"chart": {"result": None, "error": {"code": "Not Found"}}},
        {"chart": {"result": []}},
        {"unexpected": True},
        [],
        {"chart": {"result": [{"timestamp": [1], "indicators": {"quote": [{"close": [None]}]}}]}},
    ],
)
def test_bad_shapes_are_source_errors(body: object) -> None:
    with pytest.raises(SourceUnavailableError):
        parse_chart(body, key="X")


def test_fred_csv_skips_missing_days() -> None:
    text = "observation_date,DGS10\n2026-12-01,4.20\n2026-12-02,.\n2026-12-03,4.25\n"
    points = parse_csv(text, key="US10Y")
    assert [p.value for p in points] == [4.20, 4.25]


def test_fred_csv_with_nothing_usable_is_a_source_error() -> None:
    with pytest.raises(SourceUnavailableError):
        parse_csv("observation_date,DGS10\n2026-12-01,.\n", key="US10Y")


def _daily_body(offset: int, stamps: list[int], closes: list[float | None]) -> dict[str, object]:
    return {
        "chart": {
            "result": [
                {
                    "meta": {"gmtoffset": offset},
                    "timestamp": stamps,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": closes,
                                "low": closes,
                                "close": closes,
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }


def test_daily_bars_are_dated_in_the_exchange_time_zone() -> None:
    # 2026-12-04 03:45 UTC = 09:15 IST; offset +19800.
    nse_open = 1796355900
    body = _daily_body(19800, [nse_open - 86400, nse_open, nse_open + 60], [100.0, None, 102.0])
    bars = parse_daily(body, key="NIFTY")
    # The null bar is dropped; a repeated day keeps the later (live) bar.
    assert [(bar.day, bar.close) for bar in bars] == [
        (date(2026, 12, 3), 100.0),
        (date(2026, 12, 4), 102.0),
    ]


def test_a_new_york_future_midnight_bar_keeps_its_date() -> None:
    # 2026-12-04 00:00 New York (UTC-5) = 05:00 UTC.
    body = _daily_body(-18000, [1796360400], [88.2])
    assert parse_daily(body, key="BRENT")[0].day == date(2026, 12, 4)


def test_daily_without_bars_fails_soft() -> None:
    with pytest.raises(SourceUnavailableError):
        parse_daily(_daily_body(0, [1796364000], [None]), key="X")
    with pytest.raises(SourceUnavailableError):
        parse_daily({"chart": {"result": None}}, key="X")
