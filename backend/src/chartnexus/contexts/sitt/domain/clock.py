"""Trading days, the India close, and the terminal's mode — all from the IST clock.

Pure: the holiday set is passed in, never looked up.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from chartnexus.contexts.sitt.domain.config import (
    INDIA_CLOSE,
    IST,
    SESSION_CLOSE,
    SESSION_OPEN,
)

_SATURDAY = 5
#: More than any run of consecutive NSE holidays plus a weekend.
_MAX_SKIP_DAYS = 14


class Mode(StrEnum):
    PRE_MARKET = "pre_market"
    LIVE = "live"
    REVIEW = "review"


def is_trading_day(day: date, holidays: Collection[date]) -> bool:
    return day.weekday() < _SATURDAY and day not in holidays


def previous_trading_day(day: date, holidays: Collection[date]) -> date:
    probe = day
    for _ in range(_MAX_SKIP_DAYS):
        probe -= timedelta(days=1)
        if is_trading_day(probe, holidays):
            return probe
    raise ValueError(f"No trading day in the {_MAX_SKIP_DAYS} days before {day}.")


def next_trading_day(day: date, holidays: Collection[date]) -> date:
    probe = day
    for _ in range(_MAX_SKIP_DAYS):
        probe += timedelta(days=1)
        if is_trading_day(probe, holidays):
            return probe
    raise ValueError(f"No trading day in the {_MAX_SKIP_DAYS} days after {day}.")


def at_ist(day: date, moment: time) -> datetime:
    """``day`` at the wall-clock ``moment`` in IST."""
    return datetime.combine(day, moment, tzinfo=IST)


def last_india_close(now: datetime, holidays: Collection[date]) -> datetime:
    """The most recent 15:30 IST close at or before ``now``."""
    local = now.astimezone(IST)
    today = local.date()
    if is_trading_day(today, holidays) and local.time() >= INDIA_CLOSE:
        return at_ist(today, INDIA_CLOSE)
    return at_ist(previous_trading_day(today, holidays), INDIA_CLOSE)


def previous_india_closes(
    anchor: datetime, count: int, holidays: Collection[date]
) -> list[datetime]:
    """The ``count`` closes before ``anchor`` (itself a close), newest first."""
    closes: list[datetime] = []
    day = anchor.astimezone(IST).date()
    for _ in range(count):
        day = previous_trading_day(day, holidays)
        closes.append(at_ist(day, INDIA_CLOSE))
    return closes


def trade_date_for(now: datetime, holidays: Collection[date]) -> date:
    """The session the terminal is about.

    Before the close on a trading day it is today. After the close, or on a
    weekend or holiday, it is still the last session, which REVIEW grades,
    until midnight. A non-trading day shows the last session.
    """
    local = now.astimezone(IST)
    today = local.date()
    if is_trading_day(today, holidays):
        return today
    return previous_trading_day(today, holidays)


def session_ahead(now: datetime, holidays: Collection[date]) -> date:
    """The session the forward-looking engines prepare for.

    Today until its 15:30 close; after that (and on a weekend or holiday) the
    next trading day. So after Friday's close the levels are Monday's, built
    from Friday's completed bar.
    """
    local = now.astimezone(IST)
    today = local.date()
    if is_trading_day(today, holidays) and local.time() < SESSION_CLOSE:
        return today
    return next_trading_day(today, holidays)


def mode_at(now: datetime, holidays: Collection[date]) -> Mode:
    local = now.astimezone(IST)
    today = local.date()
    if not is_trading_day(today, holidays):
        return Mode.REVIEW
    clock = local.time()
    if clock < SESSION_OPEN:
        return Mode.PRE_MARKET
    if clock < SESSION_CLOSE:
        return Mode.LIVE
    return Mode.REVIEW


def next_open(now: datetime, holidays: Collection[date]) -> datetime:
    """The next 09:15 IST bell strictly after ``now``."""
    local = now.astimezone(IST)
    today = local.date()
    if is_trading_day(today, holidays) and local.time() < SESSION_OPEN:
        return at_ist(today, SESSION_OPEN)
    return at_ist(next_trading_day(today, holidays), SESSION_OPEN)


def chain_fresh(
    captured_at: datetime,
    now: datetime,
    holidays: Collection[date],
    *,
    live_max_age: timedelta,
    close_grace: timedelta,
) -> bool:
    """Whether an option-chain capture still describes the market.

    In session it must be recent. Outside it, it must have been taken at or
    after the last 15:30 close (less a grace for a capture just before the
    bell), so it carries that session's final open interest.
    """
    if mode_at(now, holidays) is Mode.LIVE:
        return now - captured_at <= live_max_age
    return captured_at >= last_india_close(now, holidays) - close_grace


def oi_session(captured_at: datetime, holidays: Collection[date]) -> date:
    """The session whose open interest a capture shows.

    From 09:15 on a trading day, that day's. Before the open, or on a day the
    market is shut, the last session's: nothing has traded since its close.
    """
    local = captured_at.astimezone(IST)
    if is_trading_day(local.date(), holidays) and local.time() >= SESSION_OPEN:
        return local.date()
    return previous_trading_day(local.date(), holidays)
