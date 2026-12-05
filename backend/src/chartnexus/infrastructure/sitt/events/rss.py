"""RSS headline feeds for the Event Radar.

Parsed with the standard library: no external entities are resolved, the
body is capped, and only title, link and date are kept. Titles are untrusted
text and are only ever shown or scored, never followed.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Final
from xml.etree import ElementTree

import httpx

from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.events import Headline

#: (name, url). Business Standard answered 403 to a plain client, so it is left out.
FEEDS: Final = (
    ("ET Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/marketreports.xml"),
    ("Mint Markets", "https://www.livemint.com/rss/markets"),
)
_MAX_BYTES: Final = 2_000_000
_UA: Final = {"User-Agent": "Mozilla/5.0 (compatible; ChartNexus/1.0)"}


class RssFeed:
    def __init__(
        self, http: httpx.AsyncClient, name: str, url: str, *, timeout: float = 15.0
    ) -> None:
        self._http = http
        self._name = name
        self._url = url
        self._timeout = timeout

    @property
    def name(self) -> str:
        return self._name

    async def fetch(self) -> list[Headline]:
        try:
            response = await self._http.get(
                self._url, headers=_UA, timeout=self._timeout, follow_redirects=True
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceUnavailableError(f"{self._name}: {type(exc).__name__}") from None
        if len(response.content) > _MAX_BYTES:
            raise SourceUnavailableError(f"{self._name}: feed too large")
        try:
            return parse_rss(response.content, self._name)
        except ElementTree.ParseError:
            raise SourceUnavailableError(f"{self._name}: unreadable feed") from None


def parse_rss(body: bytes, source: str) -> list[Headline]:
    root = ElementTree.fromstring(body)  # noqa: S314 - stdlib expat: no external entities
    out: list[Headline] = []
    for item in root.iter("item"):
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        if not title:
            continue
        published = _date(item.findtext("pubDate"))
        if published is None:
            continue
        key = hashlib.sha256((link or title).encode()).hexdigest()[:40]
        out.append(Headline(key=key, title=title, link=link, source=source, published_at=published))
    return out


def _date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(raw.strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
