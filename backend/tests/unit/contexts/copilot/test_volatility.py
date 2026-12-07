"""Volatility read for Hella's ``get_volatility``: domain maths and the tool's text."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from chartnexus.contexts.copilot.domain import volatility
from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import (
    DataSource,
    OptionChain,
    OptionQuote,
    Provenance,
    Quote,
    StrikeRow,
)
from chartnexus.infrastructure.agent.langgraph.tools import (
    _fmt_oi_change,
    _fmt_volatility,
    build_agent_tools,
)
from chartnexus.shared_kernel.types.identifiers import TenantId

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 7, 8, 30, tzinfo=UTC)


def test_expected_move_and_skew() -> None:
    assert volatility.expected_move(120.0, 110.0) == 230.0
    assert volatility.expected_move(None, 110.0) is None
    assert volatility.skew(12.0, 13.5) == pytest.approx(1.5)
    assert volatility.skew(None, 13.5) is None


def test_iv_rank_needs_enough_sessions() -> None:
    short = volatility.iv_context([12.0, 14.0], 13.0)
    assert short.rank is None
    assert short.sessions == 2

    history = [10.0 + i for i in range(11)]  # 10..20
    ctx = volatility.iv_context(history, 19.0)
    assert ctx.rank == pytest.approx(90.0)
    assert ctx.average == pytest.approx(15.0)


@pytest.mark.parametrize(
    ("current", "word"),
    [(11.0, "cheap"), (15.0, "fair"), (19.5, "expensive")],
)
def test_verdict_from_rank(current: float, word: str) -> None:
    ctx = volatility.iv_context([10.0 + i for i in range(11)], current)
    assert f"premiums {word}" in volatility.verdict(ctx, None)
    assert "IV rank over 11 sessions" in volatility.verdict(ctx, None)


def test_verdict_falls_back_and_says_so() -> None:
    thin = volatility.iv_context([], 13.0)
    assert "intraday IV percentile" in volatility.verdict(thin, 85.0)
    assert "not enough IV history" in volatility.verdict(thin, None)


def _quote(price: str, iv: str | None) -> OptionQuote:
    return OptionQuote(
        last_price=Decimal(price),
        open_interest=1,
        open_interest_change=0,
        volume=1,
        implied_volatility=Decimal(iv) if iv else None,
    )


def _chain() -> OptionChain:
    rows = tuple(
        StrikeRow(
            strike=Decimal(strike),
            call=_quote(str(150 - (strike - 25800) // 2), "12.0"),
            put=_quote(str(140 + (strike - 25800) // 2), "13.0"),
        )
        for strike in range(25600, 26050, 50)
    )
    return OptionChain(
        instrument=InstrumentSymbol("NIFTY"),
        expiry="2026-12-08",
        spot_price=Decimal("25810"),
        strikes=rows,
        provenance=Provenance(source=DataSource.LIVE, fetched_at=NOW),
        india_vix=Decimal("13.2"),
        india_vix_change_percent=Decimal("4.1"),
    )


def test_volatility_text_has_vix_premiums_and_move() -> None:
    history = {"sessions": [{"d": f"2026-11-{i:02d}", "iv": 10.0 + i} for i in range(1, 12)]}
    text = _fmt_volatility("NIFTY", _chain(), history)
    assert "India VIX 13.20 (+4.10% today)" in text
    assert "ATM 25,800 IV 12.50%" in text
    assert "skew (put IV - call IV) +1.00 pts (puts bid" in text
    assert "ATM straddle 290.0" in text
    assert "11-session average" in text
    # ATM plus two strikes either side.
    assert text.count(": CE ") == 5
    assert "[live]" in text


def test_volatility_text_without_history_or_iv() -> None:
    chain = _chain()
    bare = OptionChain(
        instrument=chain.instrument,
        expiry=chain.expiry,
        spot_price=chain.spot_price,
        strikes=tuple(
            StrikeRow(strike=r.strike, call=_quote("100", None), put=_quote("90", None))
            for r in chain.strikes
        ),
        provenance=chain.provenance,
    )
    text = _fmt_volatility("NIFTY", bare, {})
    assert "skew n/a" in text
    assert "not enough IV history" in text
    assert "None" not in text


def test_oi_change_text() -> None:
    payload = {
        "data_quality": "intraday",
        "expiry_date": "2026-12-08",
        "atm_strike": 25800.0,
        "lot_size": 75,
        "t": ["2026-12-07T08:00:00Z", "2026-12-07T08:30:00Z"],
        "fut": [25850.0, 25820.0],
        "contracts": [
            {"strike": 25800.0, "option_type": "PE", "oi": [1000, 4000]},
            {"strike": 26000.0, "option_type": "CE", "oi": [5000, 9000]},
        ],
    }
    text = _fmt_oi_change("NIFTY", payload, 30)
    assert "13:30→14:00 IST, 30 min" in text
    assert "net put OI +3,000" in text and "Net call OI +4,000" in text
    assert "Put writing: 25800 +3,000" in text
    assert "future 25,850 → 25,820 (-30.0)" in text


def test_oi_change_text_with_an_empty_archive() -> None:
    text = _fmt_oi_change("NIFTY", {"data_quality": "empty", "t": []}, 30)
    assert "no intraday OI history" in text


def test_oi_change_text_flags_a_short_archive_and_live_proxy() -> None:
    base = {
        "t": ["2026-12-07T08:20:00Z", "2026-12-07T08:30:00Z"],
        "contracts": [{"strike": 25800.0, "option_type": "PE", "oi": [1, 2]}],
    }
    assert "only 10 min" in _fmt_oi_change("NIFTY", {**base, "data_quality": "intraday"}, 30)
    assert "estimated" in _fmt_oi_change("NIFTY", {**base, "data_quality": "live_proxy"}, 30)


# -- get_spot never hands the model a simulated price next to live data ------


class _Market:
    def __init__(self, sources: list[DataSource]) -> None:
        self._sources = sources
        self.calls = 0

    async def spot(self, query: object) -> object:
        source = self._sources[min(self.calls, len(self._sources) - 1)]
        self.calls += 1
        price = "24048" if source is DataSource.MOCK else "25738"
        return Quote(
            instrument=InstrumentSymbol("NIFTY"),
            price=Decimal(price),
            change=None,
            change_percent=None,
            provenance=Provenance(source=source, fetched_at=NOW),
        )

    async def option_chain(self, query: object) -> OptionChain:
        return _chain()


async def _spot_text(market: _Market) -> str:
    tools = build_agent_tools(TenantId(uuid4()), market, object())  # type: ignore[arg-type]
    spot = next(t for t in tools if t.name == "get_spot")
    return str(await spot.ainvoke({"symbol": "NIFTY"}))


async def test_spot_retries_once_after_a_mock_blip() -> None:
    market = _Market([DataSource.MOCK, DataSource.LIVE])
    text = await _spot_text(market)
    assert "25,738" in text and "[live]" in text
    assert market.calls == 2


async def test_spot_falls_back_to_the_live_chain() -> None:
    text = await _spot_text(_Market([DataSource.MOCK]))
    assert "spot 25,810" in text
    assert "from the option chain" in text
    assert "24,048" not in text
