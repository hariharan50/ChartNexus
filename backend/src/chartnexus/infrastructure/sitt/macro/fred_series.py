"""End-of-day US Treasury yields from FRED's public CSV, used when Yahoo fails.

Daily prints only, so a FRED reading is always marked delayed (stale) and has
no same-window z-score: it keeps the yield chip from going blank, it never
feeds a live score. No API key is needed for the graph CSV.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, time
from typing import Final

import httpx

from chartnexus.contexts.sitt.domain.config import IndicatorSpec
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.readings import Point, Series

URL: Final = "https://fred.stlouisfed.org/graph/fredgraph.csv"
SOURCE: Final = "fred"
#: Only the tail matters: the latest print and the one before it.
_KEEP: Final = 30
#: FRED dates a print by the day; treat it as that day's US close (≈ 21:00 UTC).
_PRINT_TIME: Final = time(21, 0, tzinfo=UTC)


class FredSeriesSource:
    """Implements ``sitt.MacroSeriesSource`` for indicators with a FRED id."""

    def __init__(self, http: httpx.AsyncClient, *, timeout_seconds: float = 10.0) -> None:
        self._http = http
        self._timeout = httpx.Timeout(timeout_seconds)

    @property
    def name(self) -> str:
        return SOURCE

    def supports(self, spec: IndicatorSpec) -> bool:
        return spec.fred is not None

    async def series(self, spec: IndicatorSpec) -> Series:
        if spec.fred is None:
            raise SourceUnavailableError(f"{spec.key}: no FRED series")
        try:
            response = await self._http.get(URL, params={"id": spec.fred}, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise SourceUnavailableError(f"{spec.key}: {type(exc).__name__}") from None
        if response.status_code != httpx.codes.OK:
            raise SourceUnavailableError(f"{spec.key}: HTTP {response.status_code}")
        return Series(points=parse_csv(response.text, key=spec.key), source=SOURCE, daily=True)


def parse_csv(text: str, *, key: str) -> tuple[Point, ...]:
    """``observation_date,<ID>`` rows; FRED writes ``.`` for a missing day."""
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or len(header) < 2:  # noqa: PLR2004 - date + value
        raise SourceUnavailableError(f"{key}: unexpected CSV header")
    points: list[Point] = []
    for row in reader:
        if len(row) < 2:  # noqa: PLR2004
            continue
        raw_day, raw_value = row[0].strip(), row[1].strip()
        if not raw_value or raw_value == ".":
            continue
        try:
            day = date.fromisoformat(raw_day)
            value = float(raw_value)
        except ValueError:
            continue
        points.append(Point(at=datetime.combine(day, _PRINT_TIME), value=value))
    if not points:
        raise SourceUnavailableError(f"{key}: empty series")
    return tuple(points[-_KEEP:])
