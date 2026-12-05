"""Night batch: recompute the MPI's adaptive weights from the last 20 sessions."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from chartnexus.contexts.sitt.application.ports import (
    Clock,
    DailyStore,
    MacroSeriesSource,
    WeightsStore,
)
from chartnexus.contexts.sitt.domain.clock import at_ist
from chartnexus.contexts.sitt.domain.config import (
    INDIA_CLOSE,
    INDICATORS_BY_KEY,
    IST,
    SittConfig,
)
from chartnexus.contexts.sitt.domain.engines.adaptive_weights import (
    compute_adaptive_weights,
    nifty_gaps,
    overnight_changes,
)
from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError

#: Calendar days of NIFTY bars to load: comfortably more than 20 sessions.
_LOOKBACK_DAYS = 60


class NotEnoughHistoryError(SourceUnavailableError):
    """NIFTY's daily bars are missing, so there are no gaps to correlate with."""


class UpdateAdaptiveWeights:
    def __init__(
        self,
        *,
        intraday: Sequence[MacroSeriesSource],
        daily: DailyStore,
        weights: WeightsStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._intraday = tuple(intraday)
        self._daily = daily
        self._weights = weights
        self._clock = clock
        self._config = config

    async def __call__(self) -> AdaptiveWeights:
        now = self._clock.now()
        today = now.astimezone(IST).date()
        loaded = await self._daily.load({"NIFTY": today - timedelta(days=_LOOKBACK_DAYS)})
        nifty = next((item for item in loaded if item.key == "NIFTY"), None)
        bars = [bar for bar in nifty.bars if at_ist(bar.day, INDIA_CLOSE) <= now] if nifty else []
        if len(bars) < 2:  # noqa: PLR2004 - a gap needs two sessions
            raise NotEnoughHistoryError("no NIFTY daily bars stored yet")
        sessions: list[date] = [bar.day for bar in bars]
        gaps = nifty_gaps(bars)

        changes: dict[str, dict[date, float]] = {}
        for key, _ in self._config.macro.base_weights:
            spec = INDICATORS_BY_KEY[key]
            for source in self._intraday:
                if not source.supports(spec):
                    continue
                try:
                    series = await source.series(spec)
                except SourceUnavailableError:
                    continue
                if series.daily:
                    continue  # end-of-day prints have no 09:15 value
                changes[key] = overnight_changes(spec, series.points, sessions)
                break

        result = compute_adaptive_weights(
            base=dict(self._config.macro.base_weights),
            changes=changes,
            gaps=gaps,
            as_of=today,
            config=self._config.adaptive,
        )
        await self._weights.save(result)
        return result
