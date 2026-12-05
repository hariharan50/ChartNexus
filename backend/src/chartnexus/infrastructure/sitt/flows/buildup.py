"""The index future's build-up, from the futures-board frames ChartNexus stores.

Last frame of the latest session against the last frame of the session
before, same contract only (a roll is not a build-up). Classified with
``futures_analytics``' own rule so Future Lab and SITT never disagree.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from chartnexus.contexts.futures_analytics.domain.buildup import FuturesReading, classify
from chartnexus.contexts.sitt.domain.flows import BuildUp
from chartnexus.infrastructure.persistence.postgresql.models.market.futures_board_snapshot import (
    FuturesBoardSnapshotRecord as Frame,
)
from chartnexus.infrastructure.persistence.postgresql.session import Database


class FuturesBoardBuildUp:
    """Implements ``sitt.BuildUpSource``."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def latest(self, underlying: str) -> BuildUp | None:
        async with self._database.read_session() as session:
            sessions = (
                (
                    await session.execute(
                        select(Frame.session_date)
                        .where(Frame.symbol == underlying, Frame.source == "live")
                        .distinct()
                        .order_by(Frame.session_date.desc())
                        .limit(2)
                    )
                )
                .scalars()
                .all()
            )
            if len(sessions) < 2:  # noqa: PLR2004
                return None
            frames = []
            for day in sessions:
                frame = (
                    await session.execute(
                        select(Frame)
                        .where(
                            Frame.symbol == underlying,
                            Frame.session_date == day,
                            Frame.source == "live",
                            Frame.open_interest.is_not(None),
                        )
                        .order_by(Frame.captured_at.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if frame is None:
                    return None
                frames.append(
                    (
                        frame.session_date,
                        frame.captured_at,
                        frame.price,
                        frame.open_interest,
                        frame.expiry,
                    )
                )
        (day, at, price, oi, expiry), (_, _, price_before, oi_before, expiry_before) = frames
        if expiry != expiry_before:
            return None
        reading = FuturesReading(
            symbol=underlying,
            price=Decimal(price),
            price_open=Decimal(price_before),
            open_interest=oi,
            open_interest_open=oi_before,
        )
        price_pct = reading.price_change_percent
        oi_pct = reading.oi_change_percent
        return BuildUp(
            state=classify(reading).value,
            price_pct=None if price_pct is None else float(price_pct),
            oi_pct=None if oi_pct is None else float(oi_pct),
            at=at,
            session=day,
        )
