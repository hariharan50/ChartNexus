"""Feed health in Redis (``cn:sitt:health:<source>``) and the broker probe.

Health is a small JSON blob per source with a two-day TTL: an entry nobody
has refreshed in that long reads as UNKNOWN, which is the truth.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Final

from chartnexus.contexts.broker_connections.domain.value_objects import BrokerName
from chartnexus.contexts.sitt.domain.health import FeedHealth, FeedStatus
from chartnexus.infrastructure.cache.redis.client import RedisClient
from chartnexus.infrastructure.observability.structured_logging import get_logger
from chartnexus.infrastructure.persistence.postgresql.repositories.integration.broker_connection_repository import (
    SqlAlchemyBrokerConnectionRepository,
)

log = get_logger(__name__)

_TTL_SECONDS: Final = 2 * 24 * 60 * 60
#: Shown in the header in this order. Sources the sweep never reported on are
#: still listed, as UNKNOWN, so a missing dot is never mistaken for a green one.
KNOWN_SOURCES: Final = ("yahoo", "fred", "options", "nse", "calendar", "news", "history")


class RedisHealthStore:
    """Implements ``sitt.HealthStore``."""

    def __init__(self, redis: RedisClient) -> None:
        self._redis = redis

    def _key(self, source: str) -> str:
        return self._redis.key("sitt", "health", source)

    async def record(self, source: str, status: FeedStatus, detail: str = "") -> None:
        value = json.dumps(
            {"status": status.value, "at": datetime.now(UTC).isoformat(), "detail": detail}
        )
        try:
            await self._redis.client.set(self._key(source), value, ex=_TTL_SECONDS)
        except Exception as exc:
            log.warning("sitt_health_write_failed", source=source, error=repr(exc))

    async def all(self) -> list[FeedHealth]:
        out: list[FeedHealth] = []
        for source in KNOWN_SOURCES:
            try:
                raw = await self._redis.client.get(self._key(source))
            except Exception as exc:
                log.warning("sitt_health_read_failed", source=source, error=repr(exc))
                raw = None
            out.append(_decode(source, raw))
        return out


def _decode(source: str, raw: Any) -> FeedHealth:
    if raw is None:
        return FeedHealth(source=source, status=FeedStatus.UNKNOWN, checked_at=None)
    try:
        entry = json.loads(raw if isinstance(raw, str) else raw.decode())
        return FeedHealth(
            source=source,
            status=FeedStatus(entry["status"]),
            checked_at=datetime.fromisoformat(entry["at"]),
            detail=str(entry.get("detail", "")),
        )
    except (ValueError, KeyError, TypeError):
        return FeedHealth(source=source, status=FeedStatus.UNKNOWN, checked_at=None)


class BrokerConnectionProbe:
    """Implements ``sitt.BrokerFeedProbe``: is a Kite / FYERS connection usable?

    Reads only the connection rows (status and known expiry). It makes no
    broker call and touches no account data.
    """

    def __init__(self, container: Any) -> None:
        self._container = container

    async def status(self) -> list[FeedHealth]:
        now = datetime.now(UTC)
        out: list[FeedHealth] = []
        try:
            async with self._container.database.read_session() as session:
                repository = SqlAlchemyBrokerConnectionRepository(
                    session, self._container.token_cipher
                )
                for broker in (BrokerName.KITE, BrokerName.FYERS):
                    connection = await repository.find_any_active(broker)
                    if connection is None:
                        out.append(FeedHealth(broker.value, FeedStatus.DOWN, now, "not connected"))
                    elif connection.expires_at is not None and connection.expires_at <= now:
                        out.append(FeedHealth(broker.value, FeedStatus.DOWN, now, "token expired"))
                    else:
                        out.append(FeedHealth(broker.value, FeedStatus.OK, now, "connected"))
        except Exception as exc:
            log.warning("sitt_broker_probe_failed", error=repr(exc))
            return [
                FeedHealth(broker.value, FeedStatus.UNKNOWN, None)
                for broker in (BrokerName.KITE, BrokerName.FYERS)
            ]
        return out
