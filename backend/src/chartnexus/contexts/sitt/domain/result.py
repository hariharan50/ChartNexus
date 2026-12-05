"""The one shape every SITT engine returns.

Every module — macro, gamma, gap, structure — answers with a ``ModuleResult``
so the Master Bias, the Level Ladder, the brief snapshot and the UI cards all
read one contract. A stale module carries ``score=None``: it is shown, badged,
and left out of the bias, never scored on a default.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any

SCORE_MIN = -100.0
SCORE_MAX = 100.0


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class LevelKind(StrEnum):
    SUPPORT = "support"
    RESISTANCE = "resistance"
    PIVOT = "pivot"
    BAND = "band"


@dataclass(frozen=True, slots=True)
class Level:
    price: float
    name: str
    kind: LevelKind
    #: The module that contributed it, e.g. ``gamma``. Ladder strength counts
    #: distinct sources, so this is load-bearing.
    source: str


@dataclass(frozen=True, slots=True)
class Alert:
    code: str
    message: str
    severity: Severity = Severity.WARNING


@dataclass(frozen=True, slots=True)
class ModuleResult:
    module: str
    trade_date: date
    run_slot: str
    underlying: str
    score: float | None
    label: str
    confidence: float
    stale: bool
    data_ts: datetime | None
    items: tuple[dict[str, Any], ...] = ()
    levels: tuple[Level, ...] = ()
    alerts: tuple[Alert, ...] = ()
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.stale and self.score is not None:
            raise ValueError("A stale module has no score.")
        if self.score is not None and not SCORE_MIN <= self.score <= SCORE_MAX:
            raise ValueError(f"Module score {self.score} is outside -100..+100.")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence {self.confidence} is outside 0..1.")
