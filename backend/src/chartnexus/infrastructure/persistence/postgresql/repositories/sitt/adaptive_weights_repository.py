"""Adaptive MPI weights: satisfies ``sitt.WeightsStore``."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.engines.macro import AdaptiveWeights
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittAdaptiveWeightsRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


class SqlAlchemyWeightsStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, weights: AdaptiveWeights) -> None:
        values = {
            "as_of": weights.as_of,
            "weights": dict(weights.weights),
            "correlations": dict(weights.correlations),
            "samples": dict(weights.samples),
            "driver": weights.driver,
            "computed_at": datetime.now(UTC),
        }
        statement = pg_insert(SittAdaptiveWeightsRecord).values(values)
        # Re-running the night batch replaces that night's set.
        statement = statement.on_conflict_do_update(
            index_elements=["as_of"],
            set_={key: statement.excluded[key] for key in values if key != "as_of"},
        )
        async with self._database.session() as session:
            await session.execute(statement)

    async def latest(self, on_or_before: date) -> AdaptiveWeights | None:
        statement = (
            select(SittAdaptiveWeightsRecord)
            .where(SittAdaptiveWeightsRecord.as_of <= on_or_before)
            .order_by(SittAdaptiveWeightsRecord.as_of.desc())
            .limit(1)
        )
        async with self._database.read_session() as session:
            record = (await session.execute(statement)).scalar_one_or_none()
            if record is None:
                return None
            return AdaptiveWeights(
                as_of=record.as_of,
                weights={k: float(v) for k, v in record.weights.items()},
                correlations={
                    k: None if v is None else float(v) for k, v in record.correlations.items()
                },
                samples={k: int(v) for k, v in record.samples.items()},
                driver=record.driver,
            )
