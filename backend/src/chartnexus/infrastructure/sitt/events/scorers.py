"""SITT's headline scorer: keywords only.

SITT uses no AI model (owner decision 2026-12-05). Each headline is scored by
the rules in ``domain/headline_rules.py``: impact and direction from known
market-moving phrases.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from chartnexus.contexts.sitt.domain.events import Headline
from chartnexus.contexts.sitt.domain.headline_rules import keyword_score


class KeywordScorer:
    @property
    def name(self) -> str:
        return "keywords"

    async def score(self, headlines: Sequence[Headline]) -> list[Headline]:
        return [_keywords(h) for h in headlines]


def _keywords(headline: Headline) -> Headline:
    impact, direction, reason = keyword_score(headline.title)
    return replace(headline, impact=impact, direction=direction, reason=reason, scorer="keywords")
