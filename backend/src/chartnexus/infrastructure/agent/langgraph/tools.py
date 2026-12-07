"""Read-only market-data tools Hella reasons over.

Each tool is a thin bridge from a LangChain ``StructuredTool`` to an existing
use case in ``market_data`` or ``options_analytics``. This is the sanctioned
cross-context bridge location — infrastructure may import any context; the
copilot context itself never does.

The tenant and the per-request services are captured in a closure, so the model
only ever supplies a symbol (and, for history, an interval) — never identity or
wiring. Every tool returns a compact human-readable string: the model reads it
as evidence, and keeping it terse controls token cost.

All tools are read-only. There is no tool that places or modifies an order.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from langchain_core.tools import StructuredTool

from chartnexus.contexts.copilot.domain import indicators, oi_change, skills, volatility
from chartnexus.contexts.market_data.api.dependencies import MarketServices
from chartnexus.contexts.market_data.application.queries import (
    HistoryQuery,
    OptionChainQuery,
    QuoteQuery,
)
from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import (
    CandleInterval,
    CandleSeries,
    DataSource,
    OptionChain,
)
from chartnexus.contexts.options_analytics.api.dependencies import OptionsAnalyticsServices
from chartnexus.shared_kernel.types.identifiers import TenantId

_INTERVALS = {i.value: i for i in CandleInterval}
# Lookback per interval for indicators — enough bars for EMA50/RSI without
# pulling the broker's full range on every call. Capped by the interval's own max.
_INDICATOR_DAYS = {
    CandleInterval.M1: 5,
    CandleInterval.M5: 5,
    CandleInterval.M15: 10,
    CandleInterval.H1: 30,
    CandleInterval.D1: 150,
}
# Need today + yesterday to read the previous session's OHLC.
_MIN_DAILY_CANDLES = 2
# OI-change windows the model may ask for, in minutes.
_OI_CHANGE_MIN, _OI_CHANGE_MAX, _OI_CHANGE_DEFAULT = 5, 375, 30
# Strikes either side of ATM to pull from the archive for OI change, and to
# quote premiums for in the volatility read.
_OI_CHANGE_WINDOW = 10
_PREMIUM_STRIKES = 2
_IV_HISTORY_DAYS = 90
_IST = timezone(timedelta(hours=5, minutes=30))
# Above this magnitude a value is a price (render whole); below, a ratio/%.
_PRICE_MAGNITUDE = 100.0


def build_agent_tools(  # noqa: PLR0915 - one closure per tool, by design
    tenant_id: TenantId,
    market: MarketServices,
    options: OptionsAnalyticsServices,
    *,
    lock: asyncio.Lock | None = None,
) -> list[StructuredTool]:
    """The full toolset for one request, bound to this tenant's providers.

    Pass ``lock`` to share the session lock with tools built elsewhere for the
    same request (STRYX's scan tools), so no two ever touch the session at once.
    """

    # All tools share the request's SQLAlchemy AsyncSession, which forbids
    # concurrent use. The model may call tools in parallel (Anthropic parallel
    # tool use), and LangGraph runs those concurrently — so serialise every tool
    # body on one lock. The reads are fast (mostly cached), so the cost of
    # running them one-at-a-time is negligible next to a DB-session collision.
    lock = lock or asyncio.Lock()

    def _serialise(fn: Callable[..., Awaitable[str]]) -> Callable[..., Awaitable[str]]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> str:
            async with lock:
                return await fn(*args, **kwargs)

        return wrapper

    def _instrument(symbol: str) -> InstrumentSymbol:
        return InstrumentSymbol.parse(symbol.strip().upper())

    async def get_spot(symbol: str) -> str:
        """Current index spot (last traded price) with day change. `symbol`: NIFTY, BANKNIFTY, SENSEX."""
        query = QuoteQuery(tenant_id=tenant_id, instrument=_instrument(symbol))
        quote = await market.spot(query)
        if quote.provenance.source is DataSource.MOCK:
            # A broker blip with nothing cached yet (e.g. just after a restart)
            # serves mock. Retry once, then fall back to the live chain's spot,
            # rather than hand the model a simulated price next to live data.
            quote = await market.spot(query)
        if quote.provenance.source is DataSource.MOCK:
            chain = await market.option_chain(
                OptionChainQuery(tenant_id=tenant_id, instrument=_instrument(symbol))
            )
            if chain.provenance.source is not DataSource.MOCK:
                return (
                    f"{symbol} spot {_num(chain.spot_price)} "
                    f"({_pct(chain.change_percent)}) [{chain.provenance.source.value}, "
                    "from the option chain: the spot quote was unavailable]"
                )
        return (
            f"{symbol} spot {_num(quote.price)} "
            f"({_signed(quote.change)}, {_pct(quote.change_percent)}) "
            f"[{quote.provenance.source.value}]"
        )

    async def get_futures(symbol: str) -> str:
        """Front-month futures: price, day change, day high/low, volume. `symbol`: NIFTY, BANKNIFTY, SENSEX."""
        fut = await market.futures(QuoteQuery(tenant_id=tenant_id, instrument=_instrument(symbol)))
        return (
            f"{symbol} {fut.contract} future {_num(fut.price)} "
            f"({_signed(fut.change)}, {_pct(fut.change_percent)}); "
            f"day high {_num(fut.day_high)}, day low {_num(fut.day_low)}, "
            f"volume {fut.volume:,} [{fut.provenance.source.value}]"
        )

    async def get_ohlc(symbol: str, interval: str = "15m", days: int = 5) -> str:
        """Recent OHLC candles for price-action / technical analysis.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. `interval`: 1m, 5m, 15m, 1h, 1d.
        `days`: lookback window (capped per interval). Returns the session range
        plus the most recent bars.
        """
        bar = _INTERVALS.get(interval, CandleInterval.M15)
        series = await market.history(
            HistoryQuery(
                tenant_id=tenant_id, instrument=_instrument(symbol), interval=bar, days=days
            )
        )
        return _fmt_series(symbol, series)

    async def get_previous_day_ohlc(symbol: str) -> str:
        """Yesterday's (previous session's) open/high/low/close. `symbol`: NIFTY, BANKNIFTY, SENSEX."""
        series = await market.history(
            HistoryQuery(
                tenant_id=tenant_id,
                instrument=_instrument(symbol),
                interval=CandleInterval.D1,
                days=5,
            )
        )
        daily = series.candles
        if len(daily) < _MIN_DAILY_CANDLES:
            return f"No previous-day candle available for {symbol}."
        prev = daily[-2]
        return (
            f"{symbol} previous session — open {_num(prev.open)}, high {_num(prev.high)}, "
            f"low {_num(prev.low)}, close {_num(prev.close)} [{series.provenance.source.value}]"
        )

    async def get_option_chain_summary(symbol: str) -> str:
        """Options snapshot: spot, ATM, PCR, total CE/PE OI, India VIX, and the heaviest-OI strikes.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. Use for open-interest and options-flow reads.
        """
        chain = await market.option_chain(
            OptionChainQuery(tenant_id=tenant_id, instrument=_instrument(symbol))
        )
        return _fmt_chain(symbol, chain)

    async def get_max_pain_and_pcr(symbol: str) -> str:
        """Max pain, PCR (and its change since open), and total CE/PE OI with day changes.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. This is the derived open-interest read.
        """
        view = await options.oi_view(tenant_id, _instrument(symbol).value)
        return (
            f"{symbol}: max pain {_g(view, 'max_pain')}, ATM {_g(view, 'atm_strike')}, "
            f"PCR {_g(view, 'pcr_oi')} (chg {_g(view, 'pcr_change')}); "
            f"total CE OI {_g(view, 'total_call_oi')} (chg {_g(view, 'total_call_oi_chg')}), "
            f"total PE OI {_g(view, 'total_put_oi')} (chg {_g(view, 'total_put_oi_chg')})"
        )

    async def get_gamma_exposure(symbol: str) -> str:
        """Dealer gamma: the gamma-flip / zero-gamma level, net GEX and the gamma walls.

        `symbol`: NIFTY, BANKNIFTY, SENSEX.
        """
        gex = await options.gex(tenant_id, _instrument(symbol).value)
        return _fmt_gamma(symbol, gex)

    async def get_indicators(symbol: str, interval: str = "15m") -> str:
        """Technical indicators computed from candles: RSI(14), EMA20, EMA50, VWAP, ATR(14),
        and nearest swing support/resistance.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. `interval`: 1m, 5m, 15m, 1h, 1d.
        Use for the momentum/trend/volatility read behind a technical call.
        """
        bar = _INTERVALS.get(interval, CandleInterval.M15)
        days = min(_INDICATOR_DAYS.get(bar, 10), bar.max_days)
        series = await market.history(
            HistoryQuery(
                tenant_id=tenant_id, instrument=_instrument(symbol), interval=bar, days=days
            )
        )
        return _fmt_indicators(symbol, series)

    async def get_oi_change(symbol: str, minutes: int = _OI_CHANGE_DEFAULT) -> str:
        """How option OI changed over the last `minutes` (default 30; 5-375) per strike.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. Returns net call/put OI change, the
        future's move, and the strikes with the biggest writing and unwinding on each
        side. Use it to see what writers are doing NOW, not just the day's totals.
        """
        span = max(_OI_CHANGE_MIN, min(_OI_CHANGE_MAX, int(minutes)))
        payload = await options.oi_series(
            tenant_id, _instrument(symbol).value, interval="1m", window=_OI_CHANGE_WINDOW
        )
        return _fmt_oi_change(symbol, payload, span)

    async def get_volatility(symbol: str) -> str:
        """India VIX, ATM implied volatility, IV skew, option premiums near ATM and the
        straddle's expected move, with a cheap / fair / expensive verdict on premiums.

        `symbol`: NIFTY, BANKNIFTY, SENSEX. Use before suggesting any option buy or
        sell: it gives the real premiums for entry and stop on a contract.
        """
        chain = await market.option_chain(
            OptionChainQuery(tenant_id=tenant_id, instrument=_instrument(symbol))
        )
        try:
            history = await options.iv_history(
                tenant_id, _instrument(symbol).value, days=_IV_HISTORY_DAYS
            )
        except Exception:  # the history only sharpens the verdict; never fail the read
            history = {}
        return _fmt_volatility(symbol, chain, history)

    async def get_market_status() -> str:
        """Whether the exchange is open now, the session date, and the data source."""
        status = await market.status(tenant_id)
        state = "OPEN" if status.is_open else "CLOSED"
        return (
            f"Market {state} on {status.session_date} ({status.time_ist} IST); "
            f"source {status.source.value}, hours {status.market_open}-{status.market_close}"
        )

    # Names come from the domain skill registry so the two can't desync.
    specs: list[tuple[Any, str, str]] = [
        (get_spot, skills.GET_SPOT, "Current index spot price with day change."),
        (
            get_futures,
            skills.GET_FUTURES,
            "Front-month futures price, day change, day high/low, volume.",
        ),
        (get_ohlc, skills.GET_OHLC, "Recent OHLC candles for technical / price-action analysis."),
        (
            get_previous_day_ohlc,
            skills.GET_PREVIOUS_DAY_OHLC,
            "Previous session's open/high/low/close.",
        ),
        (
            get_option_chain_summary,
            skills.GET_OPTION_CHAIN_SUMMARY,
            "Options snapshot: spot, ATM, PCR, total OI, VIX, heaviest strikes.",
        ),
        (
            get_max_pain_and_pcr,
            skills.GET_MAX_PAIN_AND_PCR,
            "Max pain, PCR and change, total CE/PE OI with day changes.",
        ),
        (get_gamma_exposure, skills.GET_GAMMA_EXPOSURE, "Dealer gamma flip / zero-gamma level."),
        (
            get_indicators,
            skills.GET_INDICATORS,
            "Technical indicators (RSI, EMA20/50, VWAP, ATR, swing S/R) from candles.",
        ),
        (
            get_oi_change,
            skills.GET_OI_CHANGE,
            "Per-strike OI writing / unwinding over the last N minutes.",
        ),
        (
            get_volatility,
            skills.GET_VOLATILITY,
            "India VIX, ATM IV, skew, premiums near ATM, expected move, cheap/expensive.",
        ),
        (
            get_market_status,
            skills.GET_MARKET_STATUS,
            "Whether the market is open and the data source.",
        ),
    ]
    return [
        StructuredTool.from_function(
            coroutine=_serialise(fn), name=name, description=fn.__doc__ or desc
        )
        for fn, name, desc in specs
    ]


# -- formatting -------------------------------------------------------------


def _fmt_series(symbol: str, series: CandleSeries) -> str:
    candles = series.candles
    if not candles:
        return f"No candles available for {symbol}."
    highs = max(c.high for c in candles)
    lows = min(c.low for c in candles)
    recent = candles[-8:]
    bars = "; ".join(
        f"{c.opened_at:%d-%b %H:%M} O{_num(c.open)} H{_num(c.high)} L{_num(c.low)} C{_num(c.close)}"
        for c in recent
    )
    return (
        f"{symbol} {series.interval.value} — range high {_num(highs)}, low {_num(lows)}, "
        f"last close {_num(candles[-1].close)} [{series.provenance.source.value}]. "
        f"Recent bars: {bars}"
    )


def _fmt_indicators(symbol: str, series: CandleSeries) -> str:
    candles = series.candles
    if not candles:
        return f"No candles available for {symbol} — indicators unavailable."
    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    closes = [float(c.close) for c in candles]
    volumes = [float(c.volume) for c in candles]
    r = indicators.compute(highs, lows, closes, volumes)
    return (
        f"{symbol} {series.interval.value} indicators ({len(candles)} bars, "
        f"{series.provenance.source.value}) — RSI14 {_num(r.rsi14)}, "
        f"EMA20 {_num(r.ema20)}, EMA50 {_num(r.ema50)}, VWAP {_num(r.vwap)}, "
        f"ATR14 {_num(r.atr14)}, swing support {_num(r.swing_support)}, "
        f"swing resistance {_num(r.swing_resistance)}, last close {_num(closes[-1])}"
    )


def _fmt_chain(symbol: str, chain: OptionChain) -> str:
    pcr = chain.put_call_ratio
    top_calls = sorted(
        (row for row in chain.strikes if row.call),
        key=lambda r: r.call.open_interest if r.call else 0,
        reverse=True,
    )[:3]
    top_puts = sorted(
        (row for row in chain.strikes if row.put),
        key=lambda r: r.put.open_interest if r.put else 0,
        reverse=True,
    )[:3]
    calls = ", ".join(f"{_num(r.strike)} ({r.call.open_interest:,})" for r in top_calls if r.call)
    puts = ", ".join(f"{_num(r.strike)} ({r.put.open_interest:,})" for r in top_puts if r.put)
    return (
        f"{symbol} chain (expiry {chain.expiry}) — spot {_num(chain.spot_price)}, "
        f"ATM {_num(chain.atm_strike)}, PCR {_num(pcr)}, "
        f"total CE OI {chain.total_call_open_interest:,}, total PE OI {chain.total_put_open_interest:,}, "
        f"India VIX {_num(chain.india_vix)} [{chain.provenance.source.value}]. "
        f"Heaviest call OI (resistance): {calls or 'n/a'}. "
        f"Heaviest put OI (support): {puts or 'n/a'}."
    )


def _fmt_oi_change(symbol: str, payload: dict[str, Any], minutes: int) -> str:
    quality = str(payload.get("data_quality") or "empty")
    times = [_parse_ts(t) for t in payload.get("t") or []]
    if quality == "empty" or len(times) < 2 or any(t is None for t in times):  # noqa: PLR2004
        return (
            f"{symbol}: no intraday OI history yet today (archive {quality}), so OI change "
            "over time is unavailable. Use the day totals from the OI tools instead."
        )
    change = oi_change.compute(
        [t for t in times if t is not None],
        list(payload.get("fut") or []),
        list(payload.get("contracts") or []),
        minutes,
    )
    if change is None:
        return f"{symbol}: not enough OI captures to measure a change."

    def rows(items: tuple[oi_change.ContractChange, ...]) -> str:
        return ", ".join(f"{c.strike:g} {c.change:+,}" for c in items) or "none"

    note = ""
    if quality != "intraday":
        note = " (estimated: archive not running, change is from the session open)"
    elif change.minutes + 1 < minutes:
        note = f" (only {change.minutes} min of captures available)"
    fut = ""
    if change.future_start is not None and change.future_end is not None:
        fut = (
            f"; future {_num(change.future_start)} → {_num(change.future_end)} "
            f"({change.future_end - change.future_start:+,.1f})"
        )
    return (
        f"{symbol} OI change {change.start.astimezone(_IST):%H:%M}→"
        f"{change.end.astimezone(_IST):%H:%M} IST, "
        f"{change.minutes} min{note}, expiry {payload.get('expiry_date') or 'n/a'}, "
        f"ATM {_num(payload.get('atm_strike'))}{fut}. "
        f"Net call OI {change.call_change:+,}, net put OI {change.put_change:+,} "
        f"→ {oi_change.bias(change)}. "
        f"Call writing: {rows(change.call_adds)}. Call unwinding: {rows(change.call_cuts)}. "
        f"Put writing: {rows(change.put_adds)}. Put unwinding: {rows(change.put_cuts)}. "
        f"(lot size {payload.get('lot_size') or 'n/a'}; OI in units)"
    )


def _fmt_volatility(symbol: str, chain: OptionChain, history: dict[str, Any]) -> str:
    atm = chain.atm_strike
    ladder = sorted(row.strike for row in chain.strikes)
    near: list[str] = []
    atm_call = atm_put = None
    if atm is not None and atm in ladder:
        i = ladder.index(atm)
        rows = {row.strike: row for row in chain.strikes}
        for strike in ladder[max(0, i - _PREMIUM_STRIKES) : i + _PREMIUM_STRIKES + 1]:
            row = rows[strike]
            if strike == atm:
                atm_call, atm_put = row.call, row.put
            ce = (
                f"CE {_num(row.call.last_price)} (IV {_iv(row.call.implied_volatility)})"
                if row.call
                else "CE n/a"
            )
            pe = (
                f"PE {_num(row.put.last_price)} (IV {_iv(row.put.implied_volatility)})"
                if row.put
                else "PE n/a"
            )
            near.append(f"{_num(strike)}: {ce}, {pe}")

    def f(value: Decimal | None) -> float | None:
        return None if value is None else float(value)

    call_iv = f(atm_call.implied_volatility) if atm_call else None
    put_iv = f(atm_put.implied_volatility) if atm_put else None
    straddle = volatility.expected_move(
        f(atm_call.last_price) if atm_call else None, f(atm_put.last_price) if atm_put else None
    )
    spot = float(chain.spot_price)
    move = (
        f"ATM straddle {straddle:,.1f} → expected move ±{straddle:,.0f} pts "
        f"(±{straddle / spot * 100:.2f}%) to expiry"
        if straddle is not None and spot
        else "straddle n/a"
    )
    sk = volatility.skew(call_iv, put_iv)
    skew_text = (
        f"skew (put IV - call IV) {sk:+.2f} pts ({'puts bid: downside fear' if sk > 0 else 'calls bid: upside chase' if sk < 0 else 'flat'})"
        if sk is not None
        else "skew n/a"
    )
    atm_iv = (
        (call_iv + put_iv) / 2 if call_iv is not None and put_iv is not None else call_iv or put_iv
    )
    sessions = [
        float(s["iv"]) for s in history.get("sessions") or [] if isinstance(s, dict) and s.get("iv")
    ]
    ctx = volatility.iv_context(sessions, atm_iv)
    avg = f"{ctx.average:.2f}%" if ctx.average is not None else "n/a"
    vix_chg = _pct(chain.india_vix_change_percent)
    return (
        f"{symbol} volatility (expiry {chain.expiry}, spot {_num(chain.spot_price)}) "
        f"[{chain.provenance.source.value}]: India VIX {_num(chain.india_vix)} ({vix_chg} today); "
        f"ATM {_num(atm)} IV {_iv(atm_iv)} vs {len(sessions)}-session average {avg}; {skew_text}; "
        f"{move}. {volatility.verdict(ctx, f(chain.iv_percentile))}. "
        f"Premiums near ATM: {'; '.join(near) or 'n/a'}."
    )


def _iv(value: Decimal | float | None) -> str:
    return "n/a" if value is None else f"{float(value):.2f}%"


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _num(value: Decimal | float | int | None) -> str:
    if value is None:
        return "n/a"
    v = float(value)
    return f"{v:,.0f}" if abs(v) >= _PRICE_MAGNITUDE else f"{v:.2f}"


def _signed(value: Decimal | None) -> str:
    if value is None:
        return "n/a"
    return (
        f"{float(value):+,.0f}" if abs(float(value)) >= _PRICE_MAGNITUDE else f"{float(value):+.2f}"
    )


def _pct(value: Decimal | None) -> str:
    return "n/a" if value is None else f"{float(value):+.2f}%"


def _fmt_gamma(symbol: str, gex: dict[str, Any]) -> str:
    """The latest GEX frame in one line.

    The GEX payload is a time series: the flip, walls and net total live on each
    frame, not at the top level. Reading the top level (as this tool once did)
    returned "n/a" for every instrument on every day, so every agent reasoned
    without dealer positioning.
    """
    frames = gex.get("frames") or []
    frame = frames[-1] if frames and isinstance(frames[-1], dict) else {}
    if not frame:
        return (
            f"{symbol}: gamma exposure unavailable — fewer than two option-chain captures "
            "today, so there is no intraday GEX profile yet"
        )
    net = frame.get("net_total")
    if isinstance(net, (int, float)) and net != 0:
        regime = (
            "dealers net long gamma (hedging dampens moves)"
            if net > 0
            else "dealers net short gamma (hedging amplifies moves)"
        )
        net_text = f"net GEX {_num(net)} Cr, {regime}"
    else:
        net_text = "net GEX flat (no gamma left — expired or unpriced chain)"

    def level(key: str) -> str:
        value = frame.get(key)
        return _num(value) if isinstance(value, (int, float)) else "n/a"

    return (
        f"{symbol} (expiry {gex.get('expiry_date') or 'n/a'}, as of {frame.get('t') or 'n/a'}): "
        f"gamma flip {level('gamma_flip')}, spot {level('spot')}; {net_text}; "
        f"call wall {level('call_wall')}, put wall {level('put_wall')}"
    )


def _g(data: dict[str, Any], key: str) -> str:
    return (
        _num(data.get(key))
        if isinstance(data.get(key), (int, float))
        else str(data.get(key, "n/a"))
    )
