"""SITT response models."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from chartnexus.contexts.sitt.application.overview import Overview
from chartnexus.contexts.sitt.application.snapshot import Snapshot
from chartnexus.contexts.sitt.domain.result import ModuleResult


class FeedModel(BaseModel):
    source: str
    status: str
    checked_at: datetime | None
    detail: str


class TickerChipModel(BaseModel):
    key: str
    label: str
    group: str
    value: float | None
    change: float | None
    unit: str
    zscore: float | None
    flash: bool
    stale: bool
    tone: str
    data_ts: datetime | None
    source: str | None


class OverviewResponse(BaseModel):
    now: datetime
    mode: str
    trade_date: date
    next_open: datetime
    seconds_to_open: int
    feeds: list[FeedModel]
    ticker: list[TickerChipModel]

    @classmethod
    def of(cls, overview: Overview) -> OverviewResponse:
        return cls(
            now=overview.now,
            mode=overview.mode.value,
            trade_date=overview.trade_date,
            next_open=overview.next_open,
            seconds_to_open=overview.seconds_to_open,
            feeds=[
                FeedModel(
                    source=feed.source,
                    status=feed.status.value,
                    checked_at=feed.checked_at,
                    detail=feed.detail,
                )
                for feed in overview.feeds
            ],
            ticker=[
                TickerChipModel(
                    key=chip.key,
                    label=chip.label,
                    group=chip.group,
                    value=chip.value,
                    change=chip.change,
                    unit=chip.unit.value,
                    zscore=chip.zscore,
                    flash=chip.flash,
                    stale=chip.stale,
                    tone=chip.tone,
                    data_ts=chip.data_ts,
                    source=chip.source,
                )
                for chip in overview.ticker
            ],
        )


class JobRunResponse(BaseModel):
    job: str
    detail: str


class LevelModel(BaseModel):
    price: float
    name: str
    kind: str
    source: str


class AlertModel(BaseModel):
    code: str
    message: str
    severity: str


class ModuleModel(BaseModel):
    module: str
    underlying: str
    run_slot: str
    score: float | None
    label: str
    confidence: float
    stale: bool
    data_ts: datetime | None
    items: list[dict[str, Any]]
    levels: list[LevelModel]
    alerts: list[AlertModel]
    payload: dict[str, Any]

    @classmethod
    def of(cls, result: ModuleResult) -> ModuleModel:
        return cls(
            module=result.module,
            underlying=result.underlying,
            run_slot=result.run_slot,
            score=result.score,
            label=result.label,
            confidence=result.confidence,
            stale=result.stale,
            data_ts=result.data_ts,
            items=list(result.items),
            levels=[
                LevelModel(price=lv.price, name=lv.name, kind=lv.kind.value, source=lv.source)
                for lv in result.levels
            ],
            alerts=[
                AlertModel(code=a.code, message=a.message, severity=a.severity.value)
                for a in result.alerts
            ],
            payload=result.payload,
        )


class LadderZoneModel(BaseModel):
    low: float
    high: float
    side: str
    strength: int
    sources: list[str]
    levels: list[LevelModel]


class SnapshotResponse(BaseModel):
    underlying: str
    trade_date: date
    computed_at: datetime
    reference: float | None
    reference_day: date | None
    modules: list[ModuleModel]
    ladder: list[LadderZoneModel]

    @classmethod
    def of(cls, snapshot: Snapshot) -> SnapshotResponse:
        return cls(
            underlying=snapshot.underlying,
            trade_date=snapshot.trade_date,
            computed_at=snapshot.computed_at,
            reference=snapshot.reference,
            reference_day=snapshot.reference_day,
            modules=[ModuleModel.of(result) for result in snapshot.modules],
            ladder=[
                LadderZoneModel(
                    low=zone.low,
                    high=zone.high,
                    side=zone.side,
                    strength=zone.strength,
                    sources=list(zone.sources),
                    levels=[
                        LevelModel(
                            price=lv.price, name=lv.name, kind=lv.kind.value, source=lv.source
                        )
                        for lv in zone.levels
                    ],
                )
                for zone in snapshot.ladder
            ],
        )
