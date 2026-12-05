"""Capture NIFTY and SENSEX option chains for the Gamma Map and the Volatility Lab.

Per index: the near expiry (the first on or after the session ahead) and, when
asked, the monthly one for the term structure. Fail soft per index and per
expiry; with no live broker nothing is stored, so the modules show STALE
rather than a simulated chain.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from chartnexus.contexts.sitt.application.ports import ChainFeed, ChainStore, Clock, HealthStore
from chartnexus.contexts.sitt.domain.chain import monthly_expiry
from chartnexus.contexts.sitt.domain.clock import session_ahead
from chartnexus.contexts.sitt.domain.config import UNDERLYINGS, SittConfig
from chartnexus.contexts.sitt.domain.errors import SourceUnavailableError
from chartnexus.contexts.sitt.domain.health import FeedStatus, status_for

HEALTH_SOURCE = "options"


@dataclass(frozen=True, slots=True)
class ChainCapture:
    saved: tuple[str, ...]
    failed: tuple[str, ...]
    reasons: dict[str, str] = field(default_factory=dict)

    def describe(self) -> str:
        return f"chains {len(self.saved)} ok, failed={list(self.failed)}"


class CaptureChains:
    def __init__(
        self,
        *,
        feed: ChainFeed,
        store: ChainStore,
        health: HealthStore,
        clock: Clock,
        config: SittConfig,
    ) -> None:
        self._feed = feed
        self._store = store
        self._health = health
        self._clock = clock
        self._config = config

    async def __call__(self, *, monthly: bool = True) -> ChainCapture:
        session = session_ahead(self._clock.now(), self._config.holidays)
        saved: list[str] = []
        reasons: dict[str, str] = {}
        for underlying in UNDERLYINGS:
            listed = await self._feed.expiries(underlying)
            upcoming = [expiry for expiry in listed if expiry >= session]
            near = upcoming[0] if upcoming else None
            wanted: list[tuple[str, object]] = [("near", near)]
            if monthly and near is not None:
                far = monthly_expiry(upcoming, near)
                if far is not None and far != near:
                    wanted.append(("monthly", far))
            for role, expiry in wanted:
                label = f"{underlying}:{role}"
                try:
                    snap = await self._feed.chain(underlying, expiry)  # type: ignore[arg-type]
                except SourceUnavailableError as exc:
                    reasons[label] = str(exc)
                    continue
                await self._store.save(replace(snap, role=role))
                saved.append(label)

        failed = tuple(sorted(reasons))
        status = status_for(len(saved), len(failed))
        detail = f"{len(saved)} ok, {len(failed)} failed"
        if not saved and reasons:
            status = FeedStatus.DOWN
            detail = next(iter(reasons.values()))[:120]
        await self._health.record(HEALTH_SOURCE, status, detail)
        return ChainCapture(saved=tuple(saved), failed=failed, reasons=reasons)
