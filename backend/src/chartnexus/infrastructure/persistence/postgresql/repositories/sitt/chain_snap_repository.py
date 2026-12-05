"""Option-chain captures: satisfies ``sitt.ChainStore``."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from chartnexus.contexts.sitt.domain.chain import ChainLeg, ChainSnap
from chartnexus.infrastructure.persistence.postgresql.models.sitt.records import (
    SittChainSnapRecord,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


class SqlAlchemyChainStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, snap: ChainSnap) -> None:
        statement = (
            pg_insert(SittChainSnapRecord)
            .values(
                underlying=snap.underlying,
                role=snap.role,
                expiry=snap.expiry,
                captured_at=snap.captured_at,
                spot=snap.spot,
                future=snap.future,
                lot_size=snap.lot_size,
                source=snap.source,
                legs=[
                    [leg.strike, leg.side, leg.oi, leg.oi_change, leg.ltp, leg.iv, leg.volume]
                    for leg in snap.legs
                ],
            )
            .on_conflict_do_nothing(constraint="uq_sitt_chain_snaps_capture")
        )
        async with self._database.session() as session:
            await session.execute(statement)

    async def latest(
        self,
        underlying: str,
        role: str,
        *,
        before: datetime | None = None,
        expiry: date | None = None,
    ) -> ChainSnap | None:
        statement = select(SittChainSnapRecord).where(
            SittChainSnapRecord.underlying == underlying, SittChainSnapRecord.role == role
        )
        if before is not None:
            statement = statement.where(SittChainSnapRecord.captured_at < before)
        if expiry is not None:
            statement = statement.where(SittChainSnapRecord.expiry == expiry)
        statement = statement.order_by(SittChainSnapRecord.captured_at.desc()).limit(1)
        async with self._database.read_session() as session:
            record = (await session.execute(statement)).scalar_one_or_none()
            return None if record is None else _to_domain(record)


def _to_domain(record: SittChainSnapRecord) -> ChainSnap:
    legs = tuple(_leg(raw) for raw in record.legs)
    return ChainSnap(
        underlying=record.underlying,
        expiry=record.expiry,
        captured_at=record.captured_at,
        spot=record.spot,
        future=record.future,
        lot_size=record.lot_size,
        source=record.source,
        role=record.role,
        legs=legs,
    )


def _leg(raw: list[Any]) -> ChainLeg:
    strike, side, oi, oi_change, ltp, iv, volume = raw
    return ChainLeg(
        strike=float(strike),
        side=str(side),
        oi=int(oi),
        oi_change=int(oi_change),
        ltp=None if ltp is None else float(ltp),
        iv=None if iv is None else float(iv),
        volume=int(volume),
    )
