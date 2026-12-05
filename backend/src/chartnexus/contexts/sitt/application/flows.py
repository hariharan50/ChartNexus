"""Refresh SITT's own record of institutional flows from NSE.

NSE answers cash for the latest session only and keeps participant OI as a
dated archive, so SITT stores both per session (``sitt_flows``): the 5-day
sums, the streak and the 1-year percentiles need history NSE won't replay.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date

from chartnexus.contexts.sitt.application.ports import Clock, FlowSource, FlowStore, HealthStore
from chartnexus.contexts.sitt.domain.clock import previous_trading_day, trade_date_for
from chartnexus.contexts.sitt.domain.config import SittConfig
from chartnexus.contexts.sitt.domain.flows import FlowDay
from chartnexus.contexts.sitt.domain.health import FeedStatus

HEALTH_SOURCE = "nse"


@dataclass(frozen=True, slots=True)
class FlowRefresh:
    cash_sessions: int
    oi_sessions: int

    def describe(self) -> str:
        return f"flows cash {self.cash_sessions}, OI {self.oi_sessions}"


class RefreshFlows:
    def __init__(
        self,
        *,
        source: FlowSource,
        store: FlowStore,
        health: HealthStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._source = source
        self._store = store
        self._health = health
        self._clock = clock
        self._config = config

    async def __call__(self, *, sessions: int = 3) -> FlowRefresh:
        """Cash as published, and participant OI for the last ``sessions`` sessions."""
        cash = await self._source.cash()
        days = self._recent_sessions(sessions)
        known = {
            day.session
            for day in await self._store.load(min(days))
            if day.fii_fut_net is not None and day.fii_options_net is not None
        }
        missing = [day for day in days if day not in known]
        positions = [day for day in await self._positions(missing) if day is not None]
        await self._store.save([*cash, *positions])
        have_oi = bool(positions) or len(known) > 0
        status = (
            FeedStatus.OK
            if cash and have_oi
            else FeedStatus.DEGRADED
            if cash or have_oi
            else FeedStatus.DOWN
        )
        await self._health.record(
            HEALTH_SOURCE, status, f"cash {len(cash)}, OI new {len(positions)}, held {len(known)}"
        )
        return FlowRefresh(cash_sessions=len(cash), oi_sessions=len(positions))

    async def backfill(self, sessions: int, *, pause_seconds: float = 1.0) -> FlowRefresh:
        """Participant OI for the last ``sessions`` trading days, politely paced."""
        found: list[FlowDay] = []
        for day in self._recent_sessions(sessions):
            position = await self._source.positions(day)
            if position is not None:
                found.append(position)
            await asyncio.sleep(pause_seconds)
        await self._store.save(found)
        return FlowRefresh(cash_sessions=0, oi_sessions=len(found))

    def _recent_sessions(self, count: int) -> list[date]:
        holidays = self._config.holidays
        day = trade_date_for(self._clock.now(), holidays)
        out: list[date] = []
        for _ in range(count):
            out.append(day)
            day = previous_trading_day(day, holidays)
        return out

    async def _positions(self, days: list[date]) -> list[FlowDay | None]:
        # One at a time: NSE's archive host throttles parallel requests.
        return [await self._source.positions(day) for day in days]
