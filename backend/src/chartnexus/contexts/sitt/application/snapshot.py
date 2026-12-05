"""Every module for one index, computed from stored inputs only.

The page reads this; the slot jobs call :class:`RecordSnapshot` to keep a copy
per slot for the journal. Nothing here calls an outside service, so a page
read is cheap and never spends a provider's quota. A short in-process cache
spares the database when many people have the page open.
"""

from __future__ import annotations

import time as monotonic
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from chartnexus.contexts.sitt.application.context import ContextModules
from chartnexus.contexts.sitt.application.ports import (
    ChainAnalytics,
    ChainStore,
    Clock,
    DailyStore,
    DayRecordStore,
    ModuleStore,
    ReadingStore,
    WeightsStore,
)
from chartnexus.contexts.sitt.domain.chain import ChainFacts, ChainSnap
from chartnexus.contexts.sitt.domain.clock import at_ist, chain_fresh, oi_session, session_ahead
from chartnexus.contexts.sitt.domain.config import (
    ADR_LOCAL_YAHOO,
    INDIA_CLOSE,
    INDICATORS_BY_KEY,
    SESSION_OPEN,
    UNDERLYINGS,
    SittConfig,
)
from chartnexus.contexts.sitt.domain.daily import DailySeries, by_key
from chartnexus.contexts.sitt.domain.engines.bias import compute_bias
from chartnexus.contexts.sitt.domain.engines.daytype import DayFeatures, compute_daytype
from chartnexus.contexts.sitt.domain.engines.gamma import GammaInput, compute_gamma
from chartnexus.contexts.sitt.domain.engines.macro import compute_macro
from chartnexus.contexts.sitt.domain.engines.structure import compute_structure
from chartnexus.contexts.sitt.domain.engines.volatility import (
    ChainVol,
    VixInput,
    compute_volatility,
)
from chartnexus.contexts.sitt.domain.intraday import DayRecord
from chartnexus.contexts.sitt.domain.ladder import LadderZone, build_ladder
from chartnexus.contexts.sitt.domain.readings import MacroReading, stale_at
from chartnexus.contexts.sitt.domain.result import ModuleResult

#: Enough daily history for a 1-year VIX percentile and a 60-session high.
_HISTORY_DAYS = 400
#: USD/INR's danger zone and alert look at its multi-year high.
_LONG_HISTORY_DAYS = 5 * 366
READ_SLOT = "read"


@dataclass(frozen=True, slots=True)
class Snapshot:
    underlying: str
    #: The session prepared for (``clock.session_ahead``): today until the
    #: close, then the next trading day.
    trade_date: date
    computed_at: datetime
    #: The previous session's close: the anchor for bands and zone sides.
    reference: float | None
    reference_day: date | None
    modules: tuple[ModuleResult, ...]
    ladder: tuple[LadderZone, ...]


class GetSnapshot:
    def __init__(
        self,
        *,
        readings: ReadingStore,
        daily: DailyStore,
        weights: WeightsStore,
        chains: ChainStore,
        analytics: ChainAnalytics,
        clock: Clock,
        config: SittConfig,
        context: ContextModules | None = None,
        records: DayRecordStore | None = None,
        cache_seconds: float = 30.0,
    ) -> None:
        self._context = context
        self._records = records
        self._readings = readings
        self._daily = daily
        self._weights = weights
        self._chains = chains
        self._analytics = analytics
        self._clock = clock
        self._config = config
        self._cache_seconds = cache_seconds
        self._cache: dict[str, tuple[float, Snapshot]] = {}

    async def __call__(self, underlying: str) -> Snapshot:
        hit = self._cache.get(underlying)
        if hit is not None and monotonic.monotonic() - hit[0] < self._cache_seconds:
            return hit[1]
        snapshot = (await self.compute((underlying,), run_slot=READ_SLOT))[0]
        self._cache[underlying] = (monotonic.monotonic(), snapshot)
        return snapshot

    def forget(self) -> None:
        """Drop cached snapshots, after a job has written new inputs."""
        self._cache.clear()

    async def compute(self, underlyings: tuple[str, ...], *, run_slot: str) -> list[Snapshot]:
        now = self._clock.now()
        trade_date = session_ahead(now, self._config.holidays)
        readings = {reading.key: reading for reading in await self._readings.latest()}
        since = {
            key: trade_date - timedelta(days=_HISTORY_DAYS) for key in _daily_keys(self._config)
        }
        since["USDINR"] = trade_date - timedelta(days=_LONG_HISTORY_DAYS)
        # The gap-bucket odds read five years of each index's daily bars.
        for underlying in UNDERLYINGS:
            since[underlying] = trade_date - timedelta(days=_LONG_HISTORY_DAYS)
        daily = by_key(await self._daily.load(since))
        weights = await self._weights.latest(on_or_before=trade_date)

        macro = compute_macro(
            readings=readings,
            daily=daily,
            weights=weights,
            trade_date=trade_date,
            run_slot=run_slot,
            now=now,
            config=self._config.macro,
            reading_config=self._config.readings,
        )
        vix = _vix_input(readings.get("INDIAVIX"), daily.get("INDIAVIX"), trade_date, now)
        records = await self._day_records(underlyings, trade_date)
        global_pulse: ModuleResult | None = None
        context: dict[str, tuple[ModuleResult, ...]] = {}
        if self._context is not None:
            adjusted = self._context.adr_adjusted(readings, daily, now)
            global_pulse = self._context.global_pulse(
                adjusted, trade_date=trade_date, now=now, run_slot=run_slot
            )
            context = dict(
                await self._context.per_index(
                    underlyings,
                    readings=adjusted,
                    daily=daily,
                    mpi=None if macro.stale else macro.score,
                    trade_date=trade_date,
                    now=now,
                    run_slot=run_slot,
                    fills_1030={
                        name: {r.day: r.filled_1030 for r in rows} for name, rows in records.items()
                    },
                )
            )
        out: list[Snapshot] = []
        for underlying in underlyings:
            index = daily.get(underlying)
            gamma_input, chain_vol = await self._chain_inputs(underlying, trade_date, now)
            gamma = compute_gamma(
                underlying=underlying,
                chain=gamma_input,
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.gamma,
            )
            volatility = compute_volatility(
                underlying=underlying,
                index=index,
                vix=vix,
                vix_daily=daily.get("INDIAVIX"),
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.volatility,
                chain=chain_vol,
            )
            structure = compute_structure(
                underlying=underlying,
                index=index,
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.levels,
                records=records.get(underlying, ()),
                naked_lookback=self._config.profile.naked_lookback,
            )
            daytype = self._daytype(
                underlying,
                records.get(underlying, []),
                gap=context.get(underlying, (None,))[0],
                structure=structure,
                gamma_expiry=gamma_input.facts.expiry if gamma_input.facts is not None else None,
                vix=vix,
                trade_date=trade_date,
                run_slot=run_slot,
            )
            completed = index.before(trade_date) if index else ()
            reference = completed[-1].close if completed else None
            ladder = (
                build_ladder(
                    (
                        *gamma.levels,
                        *volatility.levels,
                        *structure.levels,
                        *(
                            level
                            for module in context.get(underlying, ())
                            for level in module.levels
                        ),
                    ),
                    reference=reference,
                    merge_pct=self._config.levels.merge_pct,
                )
                if reference is not None
                else ()
            )
            modules = (
                *((global_pulse,) if global_pulse is not None else ()),
                macro,
                *context.get(underlying, ())[:1],
                gamma,
                volatility,
                structure,
                *((daytype,) if daytype is not None else ()),
                *context.get(underlying, ())[1:],
            )
            gap_module = context.get(underlying, (None,))[0]
            gap_pct = (
                gap_module.payload.get("pct")
                if gap_module is not None and not gap_module.stale
                else None
            )
            expected_open = (
                reference * (1 + gap_pct / 100)
                if reference is not None and isinstance(gap_pct, float | int)
                else reference
            )
            expiry_day = (
                bool(gamma.payload.get("expiry_day"))
                if not gamma.stale
                else self._config.daytype.expiry_weekday(underlying, trade_date)
                == trade_date.weekday()
            )
            bias = compute_bias(
                underlying=underlying,
                modules=modules,
                expected_open=expected_open,
                expiry_day=expiry_day,
                trade_date=trade_date,
                run_slot=run_slot,
                config=self._config.bias,
            )
            out.append(
                Snapshot(
                    underlying=underlying,
                    trade_date=trade_date,
                    computed_at=now,
                    reference=reference,
                    reference_day=completed[-1].day if completed else None,
                    modules=(bias, *modules),
                    ladder=ladder,
                )
            )
        return out

    async def _day_records(
        self, underlyings: tuple[str, ...], trade_date: date
    ) -> dict[str, list[DayRecord]]:
        if self._records is None:
            return {}
        since = trade_date - timedelta(days=_LONG_HISTORY_DAYS + 366)
        return {u: await self._records.load(u, since) for u in underlyings}

    def _daytype(
        self,
        underlying: str,
        records: list[DayRecord],
        *,
        gap: ModuleResult | None,
        structure: ModuleResult,
        gamma_expiry: date | None,
        vix: VixInput | None,
        trade_date: date,
        run_slot: str,
    ) -> ModuleResult | None:
        """Day-Type Predictor; ``None`` when 1-minute records are not wired."""
        if self._records is None:
            return None
        cpr = structure.payload.get("cpr") if not structure.stale else None
        gap_pct = gap.payload.get("pct") if gap is not None and not gap.stale else None
        last = max(records, key=lambda r: r.day) if records else None
        expiry_day = self._config.daytype.expiry_weekday(underlying, trade_date)
        today = DayFeatures(
            gap_pct=gap_pct,
            vix=vix.value if vix is not None else None,
            cpr_width_pct=cpr["width_pct"] if isinstance(cpr, dict) else None,
            prev_shape=last.shape if last is not None else None,
            expiry=gamma_expiry == trade_date
            if gamma_expiry is not None
            else expiry_day == trade_date.weekday(),
        )
        return compute_daytype(
            underlying=underlying,
            records=records,
            today=today,
            trade_date=trade_date,
            run_slot=run_slot,
            config=self._config.daytype,
            gap=self._config.gap,
            levels=self._config.levels,
        )

    async def _chain_inputs(
        self, underlying: str, trade_date: date, now: datetime
    ) -> tuple[GammaInput, ChainVol]:
        config = self._config.gamma
        live_max_age = timedelta(minutes=config.live_max_age_minutes)
        grace = timedelta(minutes=config.close_grace_minutes)

        def usable(snap: ChainSnap | None, *, live_rule: bool) -> bool:
            if snap is None or snap.expiry < trade_date:
                return False
            return chain_fresh(
                snap.captured_at,
                now,
                self._config.holidays,
                live_max_age=live_max_age if live_rule else timedelta(days=36500),
                close_grace=grace,
            )

        near = await self._chains.latest(underlying, "near")
        if not usable(near, live_rule=True) or near is None:
            why = (
                "no option chain captured yet (needs a live broker connection)"
                if near is None
                else f"the last chain ({near.captured_at.isoformat()}) is stale or expired"
            )
            return GammaInput(facts=None, missing=why), ChainVol()

        # The previous session's chain: the last capture before this one's
        # session opened. Same expiry for the OI change; any for the skew.
        session_open = at_ist(oi_session(near.captured_at, self._config.holidays), SESSION_OPEN)
        baseline = await self._chains.latest(
            underlying, "near", before=session_open, expiry=near.expiry
        )
        facts = self._analytics.analyse(near, config, baseline=baseline)
        previous_snap = baseline or await self._chains.latest(
            underlying, "near", before=session_open
        )
        previous: ChainFacts | None = (
            self._analytics.analyse(previous_snap, config) if previous_snap else None
        )
        monthly_snap = await self._chains.latest(underlying, "monthly")
        monthly = (
            self._analytics.analyse(monthly_snap, config)
            if usable(monthly_snap, live_rule=False) and monthly_snap is not None
            else None
        )
        return GammaInput(facts=facts), ChainVol(near=facts, previous=previous, monthly=monthly)


class RecordSnapshot:
    """Store every module's result for one slot run (both indices)."""

    def __init__(self, *, snapshots: GetSnapshot, store: ModuleStore) -> None:
        self._snapshots = snapshots
        self._store = store

    async def __call__(self, run_slot: str) -> int:
        self._snapshots.forget()
        snapshots = await self._snapshots.compute(UNDERLYINGS, run_slot=run_slot)
        unique: dict[tuple[str, str], ModuleResult] = {}
        for snapshot in snapshots:
            for result in snapshot.modules:
                unique[(result.module, result.underlying)] = result
        await self._store.save(list(unique.values()))
        return len(unique)


def _daily_keys(config: SittConfig) -> tuple[str, ...]:
    return (*config.daily.indicator_keys, *UNDERLYINGS, *ADR_LOCAL_YAHOO)


def _vix_input(
    reading: MacroReading | None,
    series: DailySeries | None,
    trade_date: date,
    now: datetime,
) -> VixInput | None:
    """A fresh intraday India VIX if there is one, else the last daily close."""
    if reading is not None and not stale_at(reading, INDICATORS_BY_KEY["INDIAVIX"], now):
        return VixInput(value=reading.value, at=reading.data_ts, basis="live")
    if series is None:
        return None
    completed = series.before(trade_date)
    if not completed:
        return None
    last = completed[-1]
    return VixInput(value=last.close, at=at_ist(last.day, INDIA_CLOSE), basis="close")
