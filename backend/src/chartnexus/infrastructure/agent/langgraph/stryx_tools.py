"""STRYX's own tools: a one-call market snapshot and the computed setup scan.

Built on top of the shared read-only tools (``tools.py``), sharing their session
lock. Infrastructure is the sanctioned bridge, so this module reads market_data,
options_analytics and copilot's pure OI-change / volatility maths, and hands the
STRYX domain plain numbers.

* ``get_market_snapshot`` gathers status, spot, futures, the chain, max pain/PCR,
  gamma, the 30-minute OI change and the volatility read in ONE tool call — one
  model round trip instead of about nine.
* ``get_setup_scan`` computes structure on 5m/15m/1h, which entry-style triggers
  are met, a confluence score for each direction and the time-of-day verdict, and
  records them in the request's :class:`ScanState` so the agent can enforce the
  gate after the model answers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

from langchain_core.tools import StructuredTool

from chartnexus.contexts.copilot.domain import oi_change, volatility
from chartnexus.contexts.market_data.api.dependencies import MarketServices
from chartnexus.contexts.market_data.application.queries import HistoryQuery, OptionChainQuery
from chartnexus.contexts.market_data.domain.instruments import InstrumentSymbol
from chartnexus.contexts.market_data.domain.market_data import (
    CandleInterval,
    CandleSeries,
    DataSource,
    OptionChain,
)
from chartnexus.contexts.options_analytics.api.dependencies import OptionsAnalyticsServices
from chartnexus.contexts.stryx.domain import confluence, entry_styles, structure
from chartnexus.infrastructure.agent.langgraph.tools import build_agent_tools
from chartnexus.shared_kernel.domain import indicators as ind
from chartnexus.shared_kernel.types.identifiers import TenantId

_IST = timezone(timedelta(hours=5, minutes=30))
_EXPENSIVE_RANK = 70.0
_SCAN_DAYS = {CandleInterval.M5: 3, CandleInterval.M15: 6, CandleInterval.H1: 25}
_OI_WINDOW_MINUTES = 30

#: Each snapshot section: (shared tool name, extra arguments).
_SNAPSHOT: tuple[tuple[str, dict[str, Any]], ...] = (
    ("get_market_status", {}),
    ("get_spot", {}),
    ("get_futures", {}),
    ("get_option_chain_summary", {}),
    ("get_max_pain_and_pcr", {}),
    ("get_gamma_exposure", {}),
    ("get_oi_change", {"minutes": _OI_WINDOW_MINUTES}),
    ("get_volatility", {}),
)


def build_stryx_tools(  # noqa: PLR0915 - the tool closures share the request state
    tenant_id: TenantId,
    market: MarketServices,
    options: OptionsAnalyticsServices,
    state: confluence.ScanState,
    *,
    now: Any = None,
) -> list[StructuredTool]:
    """STRYX's toolset: the scan tools plus the shared tools it may drill into."""
    clock = now or (lambda: datetime.now(UTC))
    lock = asyncio.Lock()
    shared = {t.name: t for t in build_agent_tools(tenant_id, market, options, lock=lock)}

    async def get_market_snapshot(symbol: str) -> str:
        """Everything about the market in one read: status, spot, futures, option chain,
        max pain and PCR, dealer gamma, the last 30 minutes of OI change, and the
        volatility read (VIX, IV, premiums). `symbol`: NIFTY, BANKNIFTY, SENSEX.
        Call this FIRST on every scan.
        """
        lines: list[str] = []
        for name, extra in _SNAPSHOT:
            tool = shared.get(name)
            if tool is None or tool.coroutine is None:
                continue
            args = {} if name == "get_market_status" else {"symbol": symbol, **extra}
            try:
                lines.append(f"- {await tool.coroutine(**args)}")
            except Exception as exc:  # one section failing must not sink the snapshot
                lines.append(f"- {name}: unavailable ({type(exc).__name__})")
        return f"{symbol} market snapshot:\n" + "\n".join(lines)

    async def get_setup_scan(symbol: str) -> str:
        """The computed setup scan: structure on 5m / 15m / 1h (trend, BOS / CHoCH,
        liquidity sweeps, range expansion, ADX), which of the five entry styles'
        triggers are MET, the confluence score out of 10 for LONG (CE) and SHORT (PE)
        with its breakdown, and whether a LIVE call is allowed at this time.
        `symbol`: NIFTY, BANKNIFTY, SENSEX. Call it on every scan; a LIVE call below
        7/10 in its direction is downgraded automatically.
        """
        async with lock:
            return await _scan(symbol)

    async def _scan(symbol: str) -> str:
        instrument = InstrumentSymbol.parse(symbol.strip().upper())

        async def bars(interval: CandleInterval) -> CandleSeries:
            days = min(_SCAN_DAYS[interval], interval.max_days)
            return await market.history(
                HistoryQuery(
                    tenant_id=tenant_id, instrument=instrument, interval=interval, days=days
                )
            )

        m5_series = await bars(CandleInterval.M5)
        m15_series = await bars(CandleInterval.M15)
        h1_series = await bars(CandleInterval.H1)
        chain = await market.option_chain(
            OptionChainQuery(tenant_id=tenant_id, instrument=instrument)
        )
        flow = await _oi_flow(options, tenant_id, instrument.value)
        net_gex = await _net_gex(options, tenant_id, instrument.value)
        expensive = await _premiums_expensive(options, tenant_id, instrument.value, chain)

        m5_bars, m15_bars = _bars(m5_series), _bars(m15_series)
        if len(m5_bars) < 20 or len(m15_bars) < 20:  # noqa: PLR2004
            return f"{symbol}: not enough candles for a setup scan yet (5m {len(m5_bars)}, 15m {len(m15_bars)})."
        m5, m15 = structure.analyse(m5_bars), structure.analyse(m15_bars)
        h1_trend = structure.ema_trend([b.close for b in _bars(h1_series)])
        spot = float(chain.spot_price) or (m5.last_close or 0.0)
        call_wall, put_wall = _walls(chain)
        inputs = confluence.ScanInputs(
            m5=m5,
            m15=m15,
            h1_trend=h1_trend,
            spot=spot,
            vwap=_session_vwap(m5_series),
            pcr=_float(chain.put_call_ratio),
            call_oi_change=flow[0] if flow else None,
            put_oi_change=flow[1] if flow else None,
            call_wall=call_wall,
            put_wall=put_wall,
            vix_change_pct=_float(chain.india_vix_change_percent),
            premiums_expensive=expensive,
            net_gex=net_gex,
        )
        now_utc = clock()
        long_score = confluence.score(inputs, "long", now=now_utc)
        short_score = confluence.score(inputs, "short", now=now_utc)
        checks = confluence.style_checks(inputs)
        verdict = confluence.time_verdict(now_utc, expiry=_expiry(chain.expiry))

        state.scores = {"long": long_score.total, "short": short_score.total}
        state.time_ok = verdict.live_allowed
        state.time_reason = verdict.reason
        state.styles_met = tuple(c.style for c in checks if c.verdict == "MET")

        sources = {s.provenance.source for s in (m5_series, m15_series, h1_series)} | {
            chain.provenance.source
        }
        mock = (
            " WARNING: some inputs are SIMULATED (mock); do not issue a LIVE call."
            if DataSource.MOCK in sources
            else ""
        )
        styles = "\n".join(f"  - {c.style}: {c.verdict} ({c.reason})" for c in checks)
        return (
            f"{symbol} setup scan at {now_utc.astimezone(_IST):%H:%M} IST.{mock}\n"
            f"Structure: 1h trend {h1_trend}; {_describe('15m', m15)}; {_describe('5m', m5)}.\n"
            f"Session VWAP/avg {_n(inputs.vwap)} vs spot {_n(spot)}; PCR {_n2(inputs.pcr)}; "
            f"30m OI change calls {_signed(inputs.call_oi_change)}, puts {_signed(inputs.put_oi_change)}; "
            f"call wall {_n(call_wall)}, put wall {_n(put_wall)}; net GEX {_n(net_gex)} Cr; "
            f"premiums {'expensive' if expensive else 'not expensive' if expensive is False else 'unknown'}. "
            "Index candles carry no volume: the OI change is the participation proxy.\n"
            f"Entry-style triggers:\n{styles}\n"
            f"Confluence LONG (CE) {long_score.total:g}/10 [{long_score.breakdown()}]\n"
            f"Confluence SHORT (PE) {short_score.total:g}/10 [{short_score.breakdown()}]\n"
            f"Time: {'LIVE allowed' if verdict.live_allowed else 'NO new LIVE call'}: {verdict.reason}.\n"
            f"Gate: a LIVE call needs >= {confluence.LIVE_THRESHOLD:g}/10 in its direction and a MET style."
        )

    specs: list[tuple[Any, str]] = [
        (get_market_snapshot, entry_styles.GET_MARKET_SNAPSHOT),
        (get_setup_scan, entry_styles.GET_SETUP_SCAN),
    ]
    tools = [
        StructuredTool.from_function(coroutine=fn, name=name, description=fn.__doc__ or name)
        for fn, name in specs
    ]
    drill = [shared[name] for name in entry_styles.DRILL_TOOLS if name in shared]
    return [*tools, *drill]


def _bars(series: CandleSeries) -> list[structure.Bar]:
    return [
        structure.Bar(
            high=float(c.high), low=float(c.low), close=float(c.close), open=float(c.open)
        )
        for c in series.candles
    ]


def _session_vwap(series: CandleSeries) -> float | None:
    """VWAP for today's bars; index bars have no volume, so the session's average
    typical price stands in for it."""
    if not series.candles:
        return None
    day = series.candles[-1].opened_at.astimezone(_IST).date()
    today = [c for c in series.candles if c.opened_at.astimezone(_IST).date() == day]
    highs = [float(c.high) for c in today]
    lows = [float(c.low) for c in today]
    closes = [float(c.close) for c in today]
    weighted = ind.vwap(highs, lows, closes, [float(c.volume) for c in today])
    if weighted is not None:
        return weighted
    typical = [(h + lo + c) / 3 for h, lo, c in zip(highs, lows, closes, strict=True)]
    return sum(typical) / len(typical) if typical else None


def _walls(chain: OptionChain) -> tuple[float | None, float | None]:
    calls = [r for r in chain.strikes if r.call]
    puts = [r for r in chain.strikes if r.put]
    call = max(calls, key=lambda r: r.call.open_interest if r.call else 0, default=None)
    put = max(puts, key=lambda r: r.put.open_interest if r.put else 0, default=None)
    return (float(call.strike) if call else None, float(put.strike) if put else None)


async def _oi_flow(
    options: OptionsAnalyticsServices, tenant_id: TenantId, symbol: str
) -> tuple[int, int] | None:
    try:
        payload = await options.oi_series(tenant_id, symbol, interval="1m", window=10)
    except Exception:
        return None
    if str(payload.get("data_quality")) not in {"intraday", "live_proxy"}:
        return None
    times = [_ts(t) for t in payload.get("t") or []]
    if any(t is None for t in times):
        return None
    change = oi_change.compute(
        [t for t in times if t is not None],
        list(payload.get("fut") or []),
        list(payload.get("contracts") or []),
        _OI_WINDOW_MINUTES,
    )
    return None if change is None else (change.call_change, change.put_change)


async def _net_gex(
    options: OptionsAnalyticsServices, tenant_id: TenantId, symbol: str
) -> float | None:
    try:
        gex = await options.gex(tenant_id, symbol)
    except Exception:
        return None
    frames = gex.get("frames") or []
    frame = frames[-1] if frames and isinstance(frames[-1], dict) else {}
    value = frame.get("net_total")
    return float(value) if isinstance(value, (int, float)) else None


async def _premiums_expensive(
    options: OptionsAnalyticsServices, tenant_id: TenantId, symbol: str, chain: OptionChain
) -> bool | None:
    try:
        history = await options.iv_history(tenant_id, symbol, days=90)
    except Exception:
        return None
    sessions: Sequence[float] = [
        float(s["iv"]) for s in history.get("sessions") or [] if isinstance(s, dict) and s.get("iv")
    ]
    atm = chain.atm_strike
    row = next((r for r in chain.strikes if r.strike == atm), None)
    ivs = [
        float(q.implied_volatility)
        for q in ((row.call, row.put) if row else ())
        if q is not None and q.implied_volatility is not None
    ]
    ctx = volatility.iv_context(sessions, sum(ivs) / len(ivs) if ivs else None)
    return None if ctx.rank is None else ctx.rank > _EXPENSIVE_RANK


def _describe(label: str, s: structure.Structure) -> str:
    parts = [f"{label} trend {s.trend}"]
    if s.break_kind:
        parts.append(f"{s.break_kind} at {_n(s.break_level)} ({_n2(s.extension_atr)} ATR past it)")
    if s.sweep:
        parts.append(f"{s.sweep} sweep of {_n(s.sweep_level)}")
    parts.append(
        f"last bar {_n2(s.expansion)}x ATR {_n(s.atr)}, ADX {_n(s.adx)}{' rising' if s.adx_rising else ''}, "
        f"swings H {_n(s.last_swing_high)} / L {_n(s.last_swing_low)}"
    )
    return ", ".join(parts)


def _expiry(text: str) -> date | None:
    try:
        return date.fromisoformat(text[:10])
    except (TypeError, ValueError):
        return None


def _ts(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _float(value: object) -> float | None:
    try:
        return None if value is None else float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _n(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f}"


def _n2(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _signed(value: int | None) -> str:
    return "n/a" if value is None else f"{value:+,}"
