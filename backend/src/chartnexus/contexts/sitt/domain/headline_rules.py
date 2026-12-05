"""A keyword scorer for headlines, used when no LLM is configured.

Deliberately blunt and marked as such (``scorer="keywords"``): it finds the
obvious market movers (RBI, Fed, crude spikes, war, a crash) and leaves
everything else at impact 1. The LLM scorer replaces it when the owner's AI
Settings key is configured.
"""

from __future__ import annotations

import re
from typing import Final

#: (pattern, impact) — the highest match wins.
_IMPACT: Final[tuple[tuple[re.Pattern[str], int], ...]] = (
    (
        re.compile(
            r"\b(rbi|repo rate|monetary policy|fomc|fed (?:hikes|cuts|holds)|rate (?:hike|cut))\b"
        ),
        3,
    ),
    (
        re.compile(
            r"\b(war|attack|missile|sanction|emergency|crash|circuit breaker|plunge|collapse)\b"
        ),
        3,
    ),
    (re.compile(r"\b(cpi|inflation|gdp|iip|nonfarm|payrolls|jobs report|budget)\b"), 2),
    (re.compile(r"\b(crude|brent|opec|rupee|dollar|bond yield|treasury)\b"), 2),
    (re.compile(r"\b(fii|fpi|foreign investors?|outflows?|inflows?)\b"), 2),
    (re.compile(r"\b(sensex|nifty|market|stocks?|shares?|results?|earnings|q[1-4])\b"), 1),
)
_BULLISH: Final = re.compile(
    r"\b(surg(?:e|es|ed|ing)|soar(?:s|ed|ing)?|rall(?:y|ies|ied)|jump(?:s|ed)?"
    r"|gain(?:s|ed)?|ris(?:e|es|ing)|rose|up|record high|beats?|cuts? (?:rates?|repo)"
    r"|rate cuts?|inflows?|upgrade[sd]?|buy(?:ing)?)\b"
)
_BEARISH: Final = re.compile(
    r"\b(slump(?:s|ed)?|plung(?:e|es|ed)|crash(?:es|ed)?|fall(?:s|ing)?|fell|drop(?:s|ped)?"
    r"|tumbl(?:e|es|ed)|down|sell-?off|miss(?:es|ed)?|hik(?:e|es|ed)|outflows?"
    r"|downgrade[sd]?|war|attacks?|sanctions?|selling)\b"
)


def keyword_score(title: str) -> tuple[int, int, str]:
    """``(impact 0..3, direction -1/0/+1, reason)`` from the title alone."""
    text = title.lower()
    impact = 0
    matched = ""
    for pattern, level in _IMPACT:
        found = pattern.search(text)
        if found and level > impact:
            impact, matched = level, found.group(0)
    up = len(_BULLISH.findall(text))
    down = len(_BEARISH.findall(text))
    direction = 1 if up > down else -1 if down > up else 0
    reason = f"keyword '{matched}'" if matched else "no market keyword"
    return impact, direction, reason
