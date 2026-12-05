"""Intraday series from Yahoo's public chart endpoint.

Unofficial and unauthenticated, so it fails soft: any transport error, non-200
or malformed body becomes ``SourceUnavailableError`` with a short reason and
**no URL**, and the sweep moves on. Same browser headers and same "a 200 is not
a success" rule as ``infrastructure/global_markets/yahoo``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Final

import httpx

from chartnexus.contexts.sitt.domain.config import DailyConfig, IndicatorSpec, SweepConfig
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.readings import Point, Series

HOST: Final = "https://query1.finance.yahoo.com"

HEADERS: Final[dict[str, str]] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}

SOURCE: Final = "yahoo"


class YahooSeriesSource:
    """Implements ``sitt.MacroSeriesSource`` and ``sitt.DailySeriesSource``."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        sweep: SweepConfig,
        daily: DailyConfig | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._http = http
        self._sweep = sweep
        self._daily = daily or DailyConfig()
        self._timeout = httpx.Timeout(timeout_seconds)

    @property
    def name(self) -> str:
        return SOURCE

    def supports(self, spec: IndicatorSpec) -> bool:
        return bool(spec.yahoo)

    async def series(self, spec: IndicatorSpec) -> Series:
        body = await self._chart(
            spec.key,
            spec.yahoo,
            {"range": self._sweep.yahoo_range, "interval": self._sweep.yahoo_interval},
        )
        return Series(points=parse_chart(body, key=spec.key), source=SOURCE)

    async def daily(self, key: str, symbol: str) -> DailySeries:
        body = await self._chart(key, symbol, {"range": self._daily.yahoo_range, "interval": "1d"})
        return DailySeries(key=key, bars=parse_daily(body, key=key), source=SOURCE)

    async def _chart(self, key: str, symbol: str, params: dict[str, str]) -> Any:
        try:
            response = await self._http.get(
                f"{HOST}/v8/finance/chart/{symbol}",
                params=params,
                headers=HEADERS,
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            # Rebuilt without the request, so no URL reaches a log line.
            raise SourceUnavailableError(f"{key}: {type(exc).__name__}") from None
        if response.status_code != httpx.codes.OK:
            raise SourceUnavailableError(f"{key}: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise SourceUnavailableError(f"{key}: body is not JSON") from None


def parse_chart(body: Any, *, key: str) -> tuple[Point, ...]:
    """Timestamps and closes, oldest first, nulls dropped."""
    try:
        chart = body["chart"]
        if chart.get("error"):
            raise SourceUnavailableError(f"{key}: provider error")
        result = chart["result"][0]
        stamps = result.get("timestamp") or []
        closes = result["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError, AttributeError):
        raise SourceUnavailableError(f"{key}: unexpected chart shape") from None

    points = [
        Point(at=datetime.fromtimestamp(int(stamp), tz=UTC), value=float(close))
        for stamp, close in zip(stamps, closes, strict=False)
        if close is not None
    ]
    if not points:
        raise SourceUnavailableError(f"{key}: empty series")
    points.sort(key=lambda point: point.at)
    return tuple(points)


def parse_daily(body: Any, *, key: str) -> tuple[DailyBar, ...]:
    """Daily OHLC bars dated in the exchange's own time zone, oldest first.

    Yahoo stamps a daily bar at the session start in UTC; adding the exchange's
    ``gmtoffset`` gives the trading date (NSE 09:15 IST, a New York future at
    midnight local). Bars with any missing price are dropped; if a date repeats
    (Yahoo's live bar), the later one wins.
    """
    try:
        chart = body["chart"]
        if chart.get("error"):
            raise SourceUnavailableError(f"{key}: provider error")
        result = chart["result"][0]
        offset = int(result.get("meta", {}).get("gmtoffset") or 0)
        stamps = result.get("timestamp") or []
        quote = result["indicators"]["quote"][0]
        columns = (quote["open"], quote["high"], quote["low"], quote["close"])
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise SourceUnavailableError(f"{key}: unexpected chart shape") from None

    by_day: dict[object, DailyBar] = {}
    for stamp, o, h, low, c in zip(stamps, *columns, strict=False):
        if o is None or h is None or low is None or c is None:
            continue
        day = (datetime.fromtimestamp(int(stamp), tz=UTC) + timedelta(seconds=offset)).date()
        by_day[day] = DailyBar(
            day=day, open=float(o), high=float(h), low=float(low), close=float(c)
        )
    if not by_day:
        raise SourceUnavailableError(f"{key}: empty series")
    return tuple(sorted(by_day.values(), key=lambda bar: bar.day))
