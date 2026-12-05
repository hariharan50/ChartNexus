"""Phase 4 modules for the snapshot: Global Pulse, Gap, Flow, Event Radar.

Kept beside ``GetSnapshot`` rather than inside it: each needs its own stored
inputs (flows, build-up frames, calendar, headlines, GIFT history) and the
snapshot only has to hand over what it already loaded.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from chartnexus.contexts.sitt.application.ports import (
    BuildUpSource,
    ChainStore,
    EventStore,
    FlowStore,
    HeadlineStore,
    IndexWeights,
    ReadingStore,
)
from chartnexus.contexts.sitt.application.preopen import PREFIX, heavyweights
from chartnexus.contexts.sitt.domain.clock import at_ist, last_india_close
from chartnexus.contexts.sitt.domain.config import (
    ADR_UNDERLYING,
    INDICATORS_BY_KEY,
    IST,
    SESSION_OPEN,
    SittConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailyBar, DailySeries
from chartnexus.contexts.sitt.domain.engines.events import compute_events
from chartnexus.contexts.sitt.domain.engines.flow import compute_flow
from chartnexus.contexts.sitt.domain.engines.gap import (
    GapInputs,
    GiftEstimate,
    PreOpen,
    PreOpenStock,
    compute_gap,
    gift_gap,
)
from chartnexus.contexts.sitt.domain.engines.global_pulse import compute_global
from chartnexus.contexts.sitt.domain.readings import MacroReading, stale_at
from chartnexus.contexts.sitt.domain.result import ModuleResult

_CLOSE_CAPTURE = time(15, 25)
_GIFT_AT_CLOSE = timedelta(minutes=10)
_INDIA_CLOSE = time(15, 30)
_CALENDAR_FRESH = timedelta(hours=24)
_FLOW_HISTORY_DAYS = 400


class ContextModules:
    def __init__(
        self,
        *,
        readings: ReadingStore,
        chains: ChainStore,
        flows: FlowStore,
        buildups: BuildUpSource,
        events: EventStore,
        headlines: HeadlineStore,
        weights: IndexWeights,
        config: SittConfig,
    ) -> None:
        self._readings = readings
        self._chains = chains
        self._flows = flows
        self._buildups = buildups
        self._events = events
        self._headlines = headlines
        self._weights = weights
        self._config = config

    def adr_weights(self) -> dict[str, float]:
        table = self._weights.weights("NIFTY")
        return {key: table[symbol] for key, symbol in ADR_UNDERLYING.items() if symbol in table}

    def adr_adjusted(
        self, readings: Mapping[str, MacroReading], daily: Mapping[str, DailySeries], now: datetime
    ) -> dict[str, MacroReading]:
        """``readings`` with each ADR's move net of its home stock's India day.

        An ADR read after India's close is measured from its previous US
        close, so its move holds the India session that came after that
        close, already in the index's close. The stock's own day is taken
        off; FX is ignored (a few basis points). An ADR whose stock has no
        bar for the last India session is dropped rather than double counted.
        """
        india_day = last_india_close(now, self._config.holidays).astimezone(IST).date()
        out = dict(readings)
        for key, symbol in ADR_UNDERLYING.items():
            reading = out.get(key)
            if reading is None or reading.chg_since_close is None:
                continue
            series = daily.get(symbol)
            bars = series.before(india_day + timedelta(days=1)) if series else ()
            if len(bars) < 2 or bars[-1].day != india_day or not bars[-2].close:  # noqa: PLR2004
                del out[key]
                continue
            home = (bars[-1].close / bars[-2].close - 1) * 100
            out[key] = replace(reading, chg_since_close=reading.chg_since_close - home)
        return out

    def global_pulse(
        self,
        readings: Mapping[str, MacroReading],
        *,
        trade_date: date,
        now: datetime,
        run_slot: str,
    ) -> ModuleResult:
        """``readings`` must already be ADR-adjusted (:meth:`adr_adjusted`)."""
        return compute_global(
            readings=readings,
            adr_weights=self.adr_weights(),
            trade_date=trade_date,
            run_slot=run_slot,
            now=now,
            config=self._config.global_pulse,
        )

    async def per_index(
        self,
        underlyings: Sequence[str],
        *,
        readings: Mapping[str, MacroReading],
        daily: Mapping[str, DailySeries],
        mpi: float | None,
        trade_date: date,
        now: datetime,
        run_slot: str,
        fills_1030: Mapping[str, Mapping[date, bool | None]] | None = None,
    ) -> dict[str, tuple[ModuleResult, ModuleResult, ModuleResult]]:
        """``underlying → (gap, flow, events)``. ``readings`` ADR-adjusted."""
        flows = await self._flows.load(trade_date - timedelta(days=_FLOW_HISTORY_DAYS))
        horizon = self._config.events.horizon_days
        events = await self._events.between(
            trade_date - timedelta(days=1), trade_date + timedelta(days=horizon)
        )
        refreshed = await self._events.last_refreshed("forexfactory")
        calendar_ok = refreshed is not None and now - refreshed <= _CALENDAR_FRESH
        headlines = await self._headlines.since(
            now - timedelta(hours=self._config.events.headline_hours)
        )
        adr_pct = self._adr_pct(readings, now)
        nifty_gift = await self._gift("NIFTY", readings, daily.get("NIFTY"), trade_date, now)

        out: dict[str, tuple[ModuleResult, ModuleResult, ModuleResult]] = {}
        for underlying in underlyings:
            index = daily.get(underlying)
            notes: list[str] = []
            gift = nifty_gift
            if underlying != "NIFTY" and nifty_gift is not None:
                gift = GiftEstimate(pct=nifty_gift.pct, basis="via NIFTY", at=nifty_gift.at)
                notes.append("SENSEX has no GIFT contract: NIFTY's GIFT % is applied")
            gap = compute_gap(
                underlying=underlying,
                index=index,
                inputs=GapInputs(
                    gift=gift,
                    adr_pct=adr_pct,
                    mpi=mpi,
                    preopen=self._preopen(underlying, readings, trade_date),
                    notes=tuple(notes),
                    fills_1030=(fills_1030 or {}).get(underlying, {}),
                ),
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.gap,
            )
            flow = compute_flow(
                underlying=underlying,
                flows=flows,
                buildup=await self._buildups.latest(underlying),
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.flow,
                holidays=self._config.holidays,
            )
            near = await self._chains.latest(underlying, "near")
            radar = compute_events(
                underlying=underlying,
                events=events,
                headlines=headlines,
                expiry=near.expiry if near is not None else None,
                heavyweights={
                    symbol
                    for symbol, _ in heavyweights(
                        self._weights, underlying, self._config.events.heavyweight_results
                    )
                },
                calendar_ok=calendar_ok,
                trade_date=trade_date,
                run_slot=run_slot,
                now=now,
                config=self._config.events,
            )
            out[underlying] = (gap, flow, radar)
        return out

    def _adr_pct(self, readings: Mapping[str, MacroReading], now: datetime) -> float | None:
        weights = self.adr_weights()
        moves = {
            key: reading.chg_since_close
            for key in ADR_UNDERLYING
            if (reading := readings.get(key)) is not None
            and reading.chg_since_close is not None
            and not stale_at(reading, INDICATORS_BY_KEY[key], now)
            and key in weights
        }
        total = sum(weights[key] for key in moves)
        if not total:
            return None
        return sum((moves[key] or 0.0) * weights[key] for key in moves) / total

    async def _gift(
        self,
        underlying: str,
        readings: Mapping[str, MacroReading],
        index: DailySeries | None,
        trade_date: date,
        now: datetime,
    ) -> GiftEstimate | None:
        gift = readings.get("GIFT")
        completed = index.before(trade_date) if index else ()
        if gift is None or not completed:
            return None
        if now - gift.data_ts > timedelta(minutes=self._config.gap.gift_max_age_minutes):
            return None
        reference = completed[-1]
        near = await self._chains.latest(underlying, "near")
        futures_close = None
        if near is not None and near.future is not None:
            after_close = at_ist(reference.day, _CLOSE_CAPTURE)
            before_open = at_ist(trade_date, SESSION_OPEN)
            if after_close <= near.captured_at < before_open:
                futures_close = near.future
        basis = await self._basis_history(completed)
        return gift_gap(
            gift=gift.value,
            prev_close=reference.close,
            futures_close=futures_close,
            basis_history=basis,
            at=gift.data_ts,
        )

    async def _basis_history(self, completed: Sequence[DailyBar]) -> list[float]:
        """GIFT minus NIFTY at each recent close, from SITT's own GIFT readings."""
        sessions = completed[-self._config.gap.basis_sessions :]
        if not sessions:
            return []
        history = await self._readings.history("GIFT", at_ist(sessions[0].day, time(0, 0)))
        out: list[float] = []
        for bar in sessions:
            close = at_ist(bar.day, _INDIA_CLOSE)
            near = [r for r in history if abs(r.data_ts - close) <= _GIFT_AT_CLOSE]
            if near:
                best = min(near, key=lambda r: abs(r.data_ts - close))
                out.append(best.value - bar.close)
        return out

    def _preopen(
        self, underlying: str, readings: Mapping[str, MacroReading], trade_date: date
    ) -> PreOpen | None:
        index = readings.get(f"{PREFIX}{underlying}")
        if index is None or index.data_ts.astimezone(IST).date() != trade_date:
            return None
        stocks: list[PreOpenStock] = []
        for symbol, weight in heavyweights(
            self._weights, underlying, self._config.gap.heavyweights
        ):
            reading = readings.get(f"{PREFIX}{symbol}"[:16])
            if reading is None or reading.chg_since_close is None:
                continue
            if reading.data_ts.astimezone(IST).date() != trade_date:
                continue
            stocks.append(PreOpenStock(symbol=symbol, pct=reading.chg_since_close, weight=weight))
        return PreOpen(price=index.value, at=index.data_ts, stocks=tuple(stocks))
