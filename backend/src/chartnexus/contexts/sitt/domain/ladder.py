"""The Level Ladder: every module's levels merged into zones.

Levels within ``merge_pct`` of price of the zone's lowest level become one
zone. Strength is the number of **distinct modules** behind a zone, not the
number of levels: three pivots from one module are one opinion. Each zone is
placed above, below or at the reference price.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from chartnexus.contexts.sitt.domain.result import Level


@dataclass(frozen=True, slots=True)
class LadderZone:
    low: float
    high: float
    levels: tuple[Level, ...]
    sources: tuple[str, ...]
    strength: int
    #: "above" / "below" / "at" the reference price.
    side: str

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2


def build_ladder(
    levels: Iterable[Level], *, reference: float, merge_pct: float
) -> tuple[LadderZone, ...]:
    """Zones, highest price first."""
    ordered = sorted((lv for lv in levels if lv.price > 0), key=lambda lv: lv.price)
    if not ordered:
        return ()
    tolerance = reference * merge_pct / 100.0
    groups: list[list[Level]] = [[ordered[0]]]
    for level in ordered[1:]:
        if level.price - groups[-1][0].price <= tolerance:
            groups[-1].append(level)
        else:
            groups.append([level])

    zones: list[LadderZone] = []
    for group in groups:
        low, high = group[0].price, group[-1].price
        sources = tuple(sorted({lv.source for lv in group}))
        if low - tolerance <= reference <= high + tolerance:
            side = "at"
        elif low > reference:
            side = "above"
        else:
            side = "below"
        zones.append(
            LadderZone(
                low=low,
                high=high,
                levels=tuple(group),
                sources=sources,
                strength=len(sources),
                side=side,
            )
        )
    return tuple(reversed(zones))
