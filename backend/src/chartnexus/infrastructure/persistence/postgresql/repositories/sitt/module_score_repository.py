"""Module results per slot run: satisfies ``sitt.ModuleStore``.

One row per (trade date, slot, index, module). A slot that repeats in a day
(the 15-minute sweep) keeps its latest run; distinct slots (brief v1, final,
review) each keep their own row for the journal.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.result import ModuleResult
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittModuleScoreRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


def to_payload(result: ModuleResult) -> dict[str, Any]:
    return {
        "items": list(result.items),
        "levels": [
            {"price": lv.price, "name": lv.name, "kind": lv.kind.value, "source": lv.source}
            for lv in result.levels
        ],
        "alerts": [
            {"code": a.code, "message": a.message, "severity": a.severity.value}
            for a in result.alerts
        ],
        "detail": result.payload,
    }


class SqlAlchemyModuleStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, results: Sequence[ModuleResult]) -> None:
        if not results:
            return
        rows = [
            {
                "trade_date": r.trade_date,
                "run_slot": r.run_slot,
                "underlying": r.underlying,
                "module": r.module,
                "score": r.score,
                "label": r.label[:48],
                "confidence": r.confidence,
                "stale": r.stale,
                "data_ts": r.data_ts,
                "payload": to_payload(r),
            }
            for r in results
        ]
        statement = pg_insert(SittModuleScoreRecord).values(rows)
        statement = statement.on_conflict_do_update(
            constraint="uq_sitt_module_scores_run",
            set_={
                "score": statement.excluded.score,
                "label": statement.excluded.label,
                "confidence": statement.excluded.confidence,
                "stale": statement.excluded.stale,
                "data_ts": statement.excluded.data_ts,
                "payload": statement.excluded.payload,
                "updated_at": func.now(),
            },
        )
        async with self._database.session() as session:
            await session.execute(statement)
