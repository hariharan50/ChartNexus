"""The page header and ticker in one read: mode, countdown, feed dots, macro chips.

Staleness is decided here, against the clock at read time, not when the
reading was stored: a reading that was fresh at 08:45 is stale at 10:30 if no
sweep has replaced it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from chartnexus.contexts.sitt.application.ports import (
    BrokerFeedProbe,
    Clock,
    HealthStore,
    ReadingStore,
)
from chartnexus.contexts.sitt.domain.clock import Mode, mode_at, next_open, trade_date_for
from chartnexus.contexts.sitt.domain.config import INDICATORS, SittConfig, Unit
from chartnexus.contexts.sitt.domain.health import FeedHealth
from chartnexus.contexts.sitt.domain.readings import stale_at


@dataclass(frozen=True, slots=True)
class TickerChip:
    key: str
    label: str
    group: str
    value: float | None
    change: float | None
    unit: Unit
    zscore: float | None
    #: |z| at or beyond the flash threshold, on a fresh reading.
    flash: bool
    stale: bool
    #: "bearish" / "bullish" / "flat" for Indian equities, from the sign rule.
    tone: str
    data_ts: datetime | None
    source: str | None


@dataclass(frozen=True, slots=True)
class Overview:
    now: datetime
    mode: Mode
    trade_date: date
    next_open: datetime
    seconds_to_open: int
    feeds: tuple[FeedHealth, ...]
    ticker: tuple[TickerChip, ...]


class GetOverview:
    def __init__(
        self,
        *,
        readings: ReadingStore,
        health: HealthStore,
        brokers: BrokerFeedProbe,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._readings = readings
        self._health = health
        self._brokers = brokers
        self._clock = clock
        self._config = config

    async def __call__(self) -> Overview:
        now = self._clock.now()
        holidays = self._config.holidays
        opens = next_open(now, holidays)

        latest = {reading.key: reading for reading in await self._readings.latest()}
        chips: list[TickerChip] = []
        for spec in INDICATORS:
            if not spec.ticker:
                continue
            reading = latest.get(spec.key)
            if reading is None:
                chips.append(
                    TickerChip(
                        key=spec.key,
                        label=spec.label,
                        group=spec.group.value,
                        value=None,
                        change=None,
                        unit=spec.unit,
                        zscore=None,
                        flash=False,
                        stale=True,
                        tone="flat",
                        data_ts=None,
                        source=None,
                    )
                )
                continue
            stale = stale_at(reading, spec, now)
            flash = (
                not stale
                and reading.zscore is not None
                and abs(reading.zscore) >= self._config.readings.flash_z
            )
            chips.append(
                TickerChip(
                    key=spec.key,
                    label=spec.label,
                    group=spec.group.value,
                    value=reading.value,
                    change=reading.chg_since_close,
                    unit=spec.unit,
                    zscore=reading.zscore,
                    flash=flash,
                    stale=stale,
                    tone=_tone(reading.chg_since_close, up_is_bearish=spec.up_is_bearish),
                    data_ts=reading.data_ts,
                    source=reading.source,
                )
            )

        feeds = (*await self._brokers.status(), *await self._health.all())
        return Overview(
            now=now,
            mode=mode_at(now, holidays),
            trade_date=trade_date_for(now, holidays),
            next_open=opens,
            seconds_to_open=max(0, int((opens - now).total_seconds())),
            feeds=tuple(feeds),
            ticker=tuple(chips),
        )


def _tone(change: float | None, *, up_is_bearish: bool) -> str:
    if change is None or change == 0:
        return "flat"
    up = change > 0
    return "bearish" if up == up_is_bearish else "bullish"
