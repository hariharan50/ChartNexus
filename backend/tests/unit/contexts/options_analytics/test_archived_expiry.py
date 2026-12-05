"""Replaying a past session whose expiry has since rolled off.

Today's "nearest expiry" is not the contract a past session followed. Before
this, every Historical page filtered the archive by today's nearest and
reported "no session archived" for a day that had one.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from chartnexus.contexts.options_analytics.application.ports import ProviderChain
from chartnexus.contexts.options_analytics.application.session import archived_chain
from tests.unit.contexts.options_analytics.test_gex import (
    PAST,
    TENANT,
    _ladder,
    _service,
    _snap,
)

pytestmark = pytest.mark.unit

TODAY_NEAREST = "2026-08-11"
ARCHIVED = "2026-08-04"
LIVE = ProviderChain(rows=_ladder(), spot=25_000.0, lot_size=75, expiry=TODAY_NEAREST)


def _archived(minute: int, expiry: str | None = ARCHIVED):
    return replace(_snap(minute, _ladder()), expiry=expiry)


def test_the_nearest_is_repointed_at_the_archived_contract() -> None:
    chain = archived_chain(LIVE, [_archived(0), _archived(5)], requested=None)
    assert chain.expiry == ARCHIVED
    # Today's rows and spot belong to another contract and another day.
    assert (chain.rows, chain.spot, chain.lot_size) == ((), None, 75)


def test_a_held_expiry_and_a_named_expiry_are_left_alone() -> None:
    held = [_archived(0, TODAY_NEAREST), _archived(5, ARCHIVED)]
    assert archived_chain(LIVE, held, requested=None) is LIVE
    assert archived_chain(LIVE, [_archived(0)], requested=TODAY_NEAREST) is LIVE


def test_the_most_recorded_contract_wins_then_the_nearer() -> None:
    snaps = [_archived(0, "2026-08-18"), _archived(5), _archived(10)]
    assert archived_chain(LIVE, snaps, requested=None).expiry == ARCHIVED
    tie = [_archived(0, "2026-08-18"), _archived(5)]
    assert archived_chain(LIVE, tie, requested=None).expiry == ARCHIVED


def test_an_archive_without_expiries_changes_nothing() -> None:
    assert archived_chain(LIVE, [_archived(0, None)], requested=None) is LIVE
    assert archived_chain(LIVE, [], requested=None) is LIVE


async def test_gex_replays_a_day_whose_expiry_has_rolled_off() -> None:
    # The stub provider resolves "nearest" to 2026-08-11; the day archived 08-04.
    payload = await _service([_archived(0), _archived(30)])(TENANT, "NIFTY", trade_date=PAST)
    assert payload["data_quality"] == "intraday"
    assert payload["expiry_date"] == ARCHIVED
    assert len(payload["frames"]) == 2


async def test_live_mode_is_unchanged() -> None:
    # Live still filters by today's chain: an old contract's frames do not mix in.
    payload = await _service([_archived(0), _archived(30)])(TENANT, "NIFTY")
    assert payload["data_quality"] == "empty"
