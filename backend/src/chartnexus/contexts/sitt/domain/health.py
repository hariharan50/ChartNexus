"""Feed health: one status per data source, shown as the header's dots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class FeedStatus(StrEnum):
    OK = "ok"
    #: Some inputs failed or the data is older than its limit.
    DEGRADED = "degraded"
    DOWN = "down"
    #: Never checked yet (fresh install, or the loop has not run).
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class FeedHealth:
    source: str
    status: FeedStatus
    checked_at: datetime | None
    detail: str = ""


def status_for(ok: int, failed: int) -> FeedStatus:
    if ok == 0 and failed == 0:
        return FeedStatus.UNKNOWN
    if failed == 0:
        return FeedStatus.OK
    if ok == 0:
        return FeedStatus.DOWN
    return FeedStatus.DEGRADED
