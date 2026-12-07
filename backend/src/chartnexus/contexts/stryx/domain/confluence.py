"""STRYX's confluence score, style triggers and time filters — computed, not guessed.

Pure: the setup-scan tool gathers plain numbers into :class:`ScanInputs` and this
module scores both directions out of 10 with a visible breakdown, checks which of
the five entry styles' triggers the data meets, and says whether a LIVE call is
allowed at this time of day. The STRYX agent enforces the result after the model
answers: a LIVE call below :data:`LIVE_THRESHOLD` is downgraded to WATCHING.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from chartnexus.contexts.stryx.domain.structure import ADX_TRENDING, EXPANSION_RATIO, Structure

_IST = timezone(timedelta(hours=5, minutes=30))

#: A LIVE call needs at least this score in its direction.
LIVE_THRESHOLD = 7.0
#: A style with a weak record must clear this higher bar.
WEAK_STYLE_THRESHOLD = 8.0
MAX_SCORE = 10.0

#: LIVE calls only inside this window (IST).
OPEN_GUARD = time(9, 30)
CLOSE_GUARD = time(15, 0)
#: On expiry day, no option buying after this (premium decay).
EXPIRY_BUY_CUTOFF = time(14, 30)
PRIME_WINDOWS = ((time(9, 30), time(11, 30)), (time(13, 15), time(14, 45)))

#: Momentum may not chase a move already this many ATRs past its trigger.
MAX_CHASE_ATR = 1.5
#: VIX up this much today counts as a spike (buyers overpay, stops get run).
VIX_SPIKE_PCT = 8.0
#: Opposing OI wall must be at least this many 15m ATRs away.
MIN_ROOM_ATR = 1.0


@dataclass(frozen=True, slots=True)
class ScanInputs:
    m5: Structure
    m15: Structure
    h1_trend: str  # "up" | "down" | "range"
    spot: float
    vwap: float | None
    pcr: float | None
    call_oi_change: int | None  # last 30 min, units
    put_oi_change: int | None
    call_wall: float | None  # heaviest call OI strike (resistance)
    put_wall: float | None  # heaviest put OI strike (support)
    vix_change_pct: float | None
    premiums_expensive: bool | None
    net_gex: float | None  # crore; negative = dealers short gamma (moves extend)


@dataclass(frozen=True, slots=True)
class Score:
    direction: str  # "long" | "short"
    total: float
    parts: tuple[tuple[str, float, float], ...]  # (label, earned, available)

    def breakdown(self) -> str:
        return "; ".join(f"{label} {earned:g}/{avail:g}" for label, earned, avail in self.parts)


@dataclass(frozen=True, slots=True)
class StyleCheck:
    style: str
    verdict: str  # "MET" | "NEAR" | "NOT MET"
    reason: str


@dataclass(frozen=True, slots=True)
class TimeVerdict:
    live_allowed: bool
    reason: str
    prime: bool = False


@dataclass(slots=True)
class ScanState:
    """What the last setup scan found, held per request for the post-answer gate."""

    scores: dict[str, float] = field(default_factory=dict)  # "long"/"short" -> total
    time_ok: bool | None = None
    time_reason: str = ""
    styles_met: tuple[str, ...] = ()

    @property
    def ran(self) -> bool:
        return bool(self.scores)


def score(inputs: ScanInputs, direction: str, *, now: datetime) -> Score:
    long = direction == "long"
    want = "up" if long else "down"
    parts: list[tuple[str, float, float]] = []

    def add(label: str, ok: bool | None, weight: float) -> None:
        parts.append((label, weight if ok else 0.0, weight))

    add("1h trend", inputs.h1_trend == want, 1.0)
    add("15m structure", inputs.m15.direction == want, 1.0)
    add("5m break", inputs.m5.break_kind is not None and inputs.m5.direction == want, 1.0)

    flow: bool | None = None
    if inputs.call_oi_change is not None and inputs.put_oi_change is not None:
        net = inputs.put_oi_change - inputs.call_oi_change  # >0 supports longs
        flow = net > 0 if long else net < 0
    add("30m OI flow", flow, 1.5)

    pcr_ok = None if inputs.pcr is None else (inputs.pcr >= 1.0 if long else inputs.pcr < 1.0)
    add("PCR side", pcr_ok, 1.0)

    vwap_ok = (
        None
        if inputs.vwap is None
        else (inputs.spot > inputs.vwap if long else inputs.spot < inputs.vwap)
    )
    add("vs VWAP", vwap_ok, 1.0)

    add("room to wall", _room(inputs, long), 1.0)

    vol_ok = not (
        (inputs.vix_change_pct is not None and inputs.vix_change_pct > VIX_SPIKE_PCT)
        or inputs.premiums_expensive is True
    )
    add("volatility", vol_ok, 1.0)

    gamma_ok = None
    if inputs.net_gex is not None:
        # Short gamma: dealer hedging extends moves, which a directional buy needs.
        gamma_ok = inputs.net_gex < 0 or inputs.m15.direction == want
    add("gamma regime", gamma_ok, 1.0)

    add("prime time", time_verdict(now, expiry=None).prime, 0.5)

    total = round(sum(earned for _, earned, _ in parts), 1)
    return Score(direction=direction, total=total, parts=tuple(parts))


def style_checks(inputs: ScanInputs) -> tuple[StyleCheck, ...]:
    m5, m15 = inputs.m5, inputs.m15
    oi_flow = _flow_side(inputs)
    checks: list[StyleCheck] = []

    # Early: a CHoCH forming with the opposing wall unwinding.
    if m5.break_kind and m5.break_kind.startswith("choch"):
        side = "up" if m5.break_kind.endswith("up") else "down"
        verdict = "MET" if oi_flow == side else "NEAR"
        checks.append(
            StyleCheck(
                "Early",
                verdict,
                f"5m {m5.break_kind} at {_n(m5.break_level)}; OI flow {oi_flow or 'flat'}",
            )
        )
    else:
        checks.append(StyleCheck("Early", "NOT MET", "no 5m change of character"))

    # Breakout: 15m (or 5m) close beyond structure with OI agreeing.
    brk = m15 if m15.break_kind else m5
    if brk.break_kind and brk.break_kind.startswith("bos"):
        side = "up" if brk.break_kind.endswith("up") else "down"
        verdict = "MET" if oi_flow == side else "NEAR"
        checks.append(
            StyleCheck(
                "Breakout",
                verdict,
                f"close beyond {_n(brk.break_level)} ({brk.break_kind}); OI flow {oi_flow or 'flat'}",
            )
        )
    else:
        checks.append(StyleCheck("Breakout", "NOT MET", "no close beyond a swing"))

    # Momentum: expansion bar, ADX trending and rising, not over-extended.
    exp = m5.expansion or 0.0
    trending = (m5.adx or 0.0) >= ADX_TRENDING and m5.adx_rising
    extended = (m5.extension_atr or 0.0) > MAX_CHASE_ATR
    if exp >= EXPANSION_RATIO and trending and not extended and oi_flow is not None:
        checks.append(
            StyleCheck("Momentum", "MET", f"range {exp:.1f}x ATR, ADX {m5.adx:.0f} rising")
        )
    elif exp >= EXPANSION_RATIO or trending:
        why = (
            "over-extended, do not chase" if extended else f"range {exp:.1f}x ATR, ADX {_n(m5.adx)}"
        )
        checks.append(StyleCheck("Momentum", "NEAR", why))
    else:
        checks.append(StyleCheck("Momentum", "NOT MET", f"range {exp:.1f}x ATR, ADX {_n(m5.adx)}"))

    # Liquidity: a sweep and reclaim, best at an OI wall.
    if m5.sweep:
        wall = inputs.put_wall if m5.sweep == "bull" else inputs.call_wall
        at_wall = (
            wall is not None
            and m5.atr is not None
            and m5.sweep_level is not None
            and abs(wall - m5.sweep_level) <= m5.atr
        )
        checks.append(
            StyleCheck(
                "Liquidity",
                "MET" if at_wall else "NEAR",
                f"{m5.sweep} sweep of {_n(m5.sweep_level)}{' at the OI wall' if at_wall else ''}",
            )
        )
    else:
        checks.append(StyleCheck("Liquidity", "NOT MET", "no sweep and reclaim"))

    # No-Retracement: everything agrees at once.
    sides = {inputs.h1_trend, m15.direction, m5.direction, oi_flow}
    if len(sides) == 1 and None not in sides and "range" not in sides and m5.break_kind:
        checks.append(StyleCheck("No-Retracement", "MET", f"1h, 15m, 5m and OI flow all {oi_flow}"))
    else:
        checks.append(
            StyleCheck("No-Retracement", "NOT MET", "timeframes and flow not all aligned")
        )
    return tuple(checks)


def time_verdict(now: datetime, *, expiry: date | None) -> TimeVerdict:
    local = now.astimezone(_IST)
    t = local.time()
    prime = any(start <= t <= end for start, end in PRIME_WINDOWS)
    if local.weekday() >= 5:  # noqa: PLR2004 - Saturday/Sunday
        return TimeVerdict(False, "market closed (weekend)")
    if t < OPEN_GUARD:
        return TimeVerdict(False, "before 09:30 IST: the open is too noisy for a new call")
    if t >= CLOSE_GUARD:
        return TimeVerdict(False, "after 15:00 IST: no new calls into the close")
    if expiry == local.date() and t >= EXPIRY_BUY_CUTOFF:
        return TimeVerdict(False, "expiry day after 14:30 IST: premium decay beats a late buy")
    return TimeVerdict(True, "inside the trading window", prime=prime)


def gate(
    state: ScanState,
    direction: str | None,
    *,
    style: str | None = None,
    weak_styles: frozenset[str] = frozenset(),
) -> str | None:
    """Why a LIVE call must be downgraded, or None when it may stand."""
    if not state.ran:
        return "no setup scan ran this turn, so the confluence score is unknown"
    if state.time_ok is False:
        return state.time_reason
    if direction not in ("long", "short"):
        return "the call names no CE/PE direction"
    need = WEAK_STYLE_THRESHOLD if style and style.lower() in weak_styles else LIVE_THRESHOLD
    got = state.scores.get(direction, 0.0)
    if got < need:
        side = "CE (long)" if direction == "long" else "PE (short)"
        return f"confluence {got:g}/10 for {side} is below {need:g}"
    return None


def direction_of(instrument: str | None) -> str | None:
    """CE is a long call, PE a short one."""
    text = (instrument or "").upper()
    if text.endswith("CE") or " CE" in text:
        return "long"
    if text.endswith("PE") or " PE" in text:
        return "short"
    return None


def _flow_side(inputs: ScanInputs) -> str | None:
    if inputs.call_oi_change is None or inputs.put_oi_change is None:
        return None
    net = inputs.put_oi_change - inputs.call_oi_change
    if net > 0:
        return "up"
    if net < 0:
        return "down"
    return None


def _room(inputs: ScanInputs, long: bool) -> bool | None:
    wall = inputs.call_wall if long else inputs.put_wall
    unit = inputs.m15.atr
    if wall is None or unit is None or unit <= 0:
        return None
    distance = (wall - inputs.spot) if long else (inputs.spot - wall)
    # A wall already behind price is not in the way.
    return distance < 0 or distance >= MIN_ROOM_ATR * unit


def _n(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f}"
