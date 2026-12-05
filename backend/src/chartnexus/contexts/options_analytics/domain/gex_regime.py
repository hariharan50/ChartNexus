"""The gamma regime: what kind of day the book is set up for.

Pure. GEX does not predict direction; it describes behaviour. Above the gamma
flip dealers are net long gamma and hedge *against* the move (sell rallies, buy
dips): expect a range, mean reversion and pinning. Below it they are net short
and hedge *with* the move: expect trends, follow-through and expanding IV.

The flip is the primary read. With no flip (a book that keeps one sign across
the whole range) the sign of total net GEX stands in, and the reading says so.
When spot's side of the flip and the total's sign disagree, the book is in
transition and the honest label is "mixed".

The sign convention is the US dealer one (dealers long calls, short puts). In
India writers are often short both sides, so treat the regime as a rough guide
and the walls and pin as the sturdier levels.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class Regime(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    MIXED = "mixed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class RegimeRead:
    regime: Regime
    #: "flip" when read off spot vs the flip, "total" when the total's sign stood in.
    basis: str


#: How far past the flip spot must settle, as a share of spot, before its side
#: counts. 0.1% is ~25 NIFTY points or ~85 SENSEX points: wider than the
#: capture-to-capture wobble of the flip itself, narrower than a real move.
FLIP_BAND = 0.001


def read_regime(
    *, spot: float, flip: float | None, net_total: float, band: float = FLIP_BAND
) -> RegimeRead:
    """Positive above the flip, negative below; the total's sign when no flip.

    Within ``band`` of the flip the book is in transition (MIXED): the flip
    moves a few points every capture, so calling a trend day on a 20-point gap
    would flip the headline back and forth all morning.
    """
    if flip is None:
        if net_total > 0.0:
            return RegimeRead(Regime.POSITIVE, "total")
        if net_total < 0.0:
            return RegimeRead(Regime.NEGATIVE, "total")
        return RegimeRead(Regime.UNKNOWN, "total")
    if abs(spot - flip) <= spot * band:
        return RegimeRead(Regime.MIXED, "flip")
    by_flip = Regime.POSITIVE if spot >= flip else Regime.NEGATIVE
    by_total = (
        Regime.POSITIVE if net_total > 0.0 else Regime.NEGATIVE if net_total < 0.0 else by_flip
    )
    if by_flip is not by_total:
        return RegimeRead(Regime.MIXED, "flip")
    return RegimeRead(by_flip, "flip")


@dataclass(frozen=True, slots=True)
class FlipPoint:
    """What a capture says about spot vs the flip."""

    t: str
    spot: float
    flip: float | None


@dataclass(frozen=True, slots=True)
class FlipCrossing:
    t: str
    #: "above" -> "below" turns the book negative; the reverse turns it positive.
    before: str
    after: str
    spot: float
    flip: float


def flip_crossings(points: Sequence[FlipPoint], *, band: float = FLIP_BAND) -> list[FlipCrossing]:
    """Every capture where spot settled on the other side of the flip.

    Spot often sits on the flip for an hour, and the flip itself moves with
    every capture, so comparing raw sides reports a "regime change" each time
    either wobbles by a point. A side is only taken once spot is more than
    ``band`` (a share of spot) clear of the flip, and a crossing is reported
    when the settled side changes. A capture with no flip says nothing.
    """
    events: list[FlipCrossing] = []
    side: str | None = None
    for point in points:
        if point.flip is None:
            continue
        gap = point.spot - point.flip
        if abs(gap) <= point.spot * band:
            continue
        now = "above" if gap > 0 else "below"
        if side is not None and now != side:
            events.append(
                FlipCrossing(t=point.t, before=side, after=now, spot=point.spot, flip=point.flip)
            )
        side = now
    return events
