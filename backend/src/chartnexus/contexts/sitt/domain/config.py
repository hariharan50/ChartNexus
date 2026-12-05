"""Every SITT threshold, weight, bucket, time and symbol, in one place.

Values are starting points from the owner's spec (docs/sitt/SPEC.md) and must
be calibrated on backfilled history before they are trusted. They live here as
frozen defaults rather than in a YAML file so they are typed, importable by
pure engines, and covered by tests. Weights the system *learns* are versioned
rows in ``sitt_adaptive_weights``, never edits to this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from enum import StrEnum
from typing import Final
from zoneinfo import ZoneInfo

IST: Final = ZoneInfo("Asia/Kolkata")

#: The NSE cash close. Macro changes are measured from here, because only what
#: moves after the Indian close can be priced into tomorrow's open.
INDIA_CLOSE: Final = time(15, 30)
SESSION_OPEN: Final = time(9, 15)
SESSION_CLOSE: Final = time(15, 30)
PRE_OPEN_START: Final = time(9, 0)
PRE_OPEN_END: Final = time(9, 8)

UNDERLYINGS: Final = ("NIFTY", "SENSEX")


class Unit(StrEnum):
    """How a change is expressed. Yields move in basis points, prices in percent."""

    PERCENT = "pct"
    BASIS_POINTS = "bp"
    POINTS = "pts"


class Group(StrEnum):
    MACRO = "macro"
    GLOBAL = "global"
    VOLATILITY = "volatility"


@dataclass(frozen=True, slots=True)
class IndicatorSpec:
    """One ticker input.

    ``up_is_bearish`` sets the sign: for SITT's macro rule, crude, yields,
    the dollar and USD/INR going *up* is bad for Indian equities.
    """

    key: str
    label: str
    group: Group
    unit: Unit
    yahoo: str
    #: FRED series used when Yahoo fails (end-of-day only), if one exists.
    fred: str | None = None
    up_is_bearish: bool = True
    #: Older than this and the reading is shown STALE and never scored.
    freshness_minutes: int = 30
    #: Shown as a chip in the ticker strip.
    ticker: bool = True


#: Ticker strip order is this order.
INDICATORS: Final[tuple[IndicatorSpec, ...]] = (
    IndicatorSpec("BRENT", "Brent", Group.MACRO, Unit.PERCENT, "BZ=F"),
    IndicatorSpec("US10Y", "US 10Y", Group.MACRO, Unit.BASIS_POINTS, "^TNX", fred="DGS10"),
    IndicatorSpec("US5Y", "US 5Y", Group.MACRO, Unit.BASIS_POINTS, "^FVX", fred="DGS5"),
    IndicatorSpec("US2Y", "US 2Y", Group.MACRO, Unit.BASIS_POINTS, "2YY=F", fred="DGS2"),
    IndicatorSpec("USDINR", "USD/INR", Group.MACRO, Unit.PERCENT, "INR=X"),
    IndicatorSpec("DXY", "DXY", Group.MACRO, Unit.PERCENT, "DX-Y.NYB"),
    IndicatorSpec("USDJPY", "USD/JPY", Group.MACRO, Unit.PERCENT, "JPY=X", up_is_bearish=False),
    IndicatorSpec("GOLD", "Gold", Group.MACRO, Unit.PERCENT, "GC=F"),
    IndicatorSpec("COPPER", "Copper", Group.MACRO, Unit.PERCENT, "HG=F", up_is_bearish=False),
    IndicatorSpec("ES", "S&P fut", Group.GLOBAL, Unit.PERCENT, "ES=F", up_is_bearish=False),
    IndicatorSpec("NQ", "Nasdaq fut", Group.GLOBAL, Unit.PERCENT, "NQ=F", up_is_bearish=False),
    IndicatorSpec("USVIX", "US VIX", Group.VOLATILITY, Unit.PERCENT, "^VIX"),
    IndicatorSpec("INDIAVIX", "India VIX", Group.VOLATILITY, Unit.PERCENT, "^INDIAVIX"),
    # Phase 4, Global Pulse. A closed market's last print is its final word
    # for the overnight window, so cash indices and ADRs stay usable for 18 h
    # (New York closes 01:30 IST; the reading must last into the Indian day).
    IndicatorSpec("GIFT", "GIFT Nifty", Group.GLOBAL, Unit.PERCENT, "", up_is_bearish=False),
    IndicatorSpec(
        "SPX",
        "S&P 500",
        Group.GLOBAL,
        Unit.PERCENT,
        "^GSPC",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
    ),
    IndicatorSpec(
        "NASDAQ",
        "Nasdaq",
        Group.GLOBAL,
        Unit.PERCENT,
        "^IXIC",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
    ),
    IndicatorSpec(
        "NIKKEI",
        "Nikkei",
        Group.GLOBAL,
        Unit.PERCENT,
        "^N225",
        up_is_bearish=False,
        freshness_minutes=12 * 60,
    ),
    IndicatorSpec(
        "KOSPI",
        "Kospi",
        Group.GLOBAL,
        Unit.PERCENT,
        "^KS11",
        up_is_bearish=False,
        freshness_minutes=12 * 60,
    ),
    IndicatorSpec(
        "HSI",
        "Hang Seng",
        Group.GLOBAL,
        Unit.PERCENT,
        "^HSI",
        up_is_bearish=False,
        freshness_minutes=12 * 60,
    ),
    IndicatorSpec(
        "HKTECH",
        "HK tech",
        Group.GLOBAL,
        Unit.PERCENT,
        "3033.HK",
        up_is_bearish=False,
        freshness_minutes=12 * 60,
        ticker=False,
    ),
    IndicatorSpec(
        "ADR_HDB",
        "HDFC Bank ADR",
        Group.GLOBAL,
        Unit.PERCENT,
        "HDB",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
        ticker=False,
    ),
    IndicatorSpec(
        "ADR_IBN",
        "ICICI Bank ADR",
        Group.GLOBAL,
        Unit.PERCENT,
        "IBN",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
        ticker=False,
    ),
    IndicatorSpec(
        "ADR_INFY",
        "Infosys ADR",
        Group.GLOBAL,
        Unit.PERCENT,
        "INFY",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
        ticker=False,
    ),
    IndicatorSpec(
        "ADR_WIT",
        "Wipro ADR",
        Group.GLOBAL,
        Unit.PERCENT,
        "WIT",
        up_is_bearish=False,
        freshness_minutes=18 * 60,
        ticker=False,
    ),
)

#: ADR → the NSE symbol whose index weight it carries (weights come from the
#: catalog's NIFTY 50 table, through the bridge).
ADR_UNDERLYING: Final[dict[str, str]] = {
    "ADR_HDB": "HDFCBANK",
    "ADR_IBN": "ICICIBANK",
    "ADR_INFY": "INFY",
    "ADR_WIT": "WIPRO",
}

INDICATORS_BY_KEY: Final[dict[str, IndicatorSpec]] = {spec.key: spec for spec in INDICATORS}


@dataclass(frozen=True, slots=True)
class BandTable:
    """A symmetric change → score table (-2..+2).

    ``|change| <= flat`` scores 0, ``<= strong`` scores ±1, beyond scores ±2.
    The sign follows the indicator's ``up_is_bearish``.
    """

    flat: float
    strong: float


#: Macro change-score tables (SPEC §5.B). Keys match ``IndicatorSpec.key``.
CHANGE_BANDS: Final[dict[str, BandTable]] = {
    "BRENT": BandTable(flat=0.75, strong=2.0),
    "US10Y": BandTable(flat=3.0, strong=8.0),
    "US5Y": BandTable(flat=3.0, strong=8.0),
    "USDINR": BandTable(flat=0.10, strong=0.30),
    "DXY": BandTable(flat=0.2, strong=0.5),
}


@dataclass(frozen=True, slots=True)
class ReadingConfig:
    #: Sessions of same-window changes behind a z-score.
    zscore_sessions: int = 20
    #: Fewer comparable windows than this and no z-score is reported.
    zscore_min_samples: int = 5
    #: |z| at or beyond this makes a ticker chip flash.
    flash_z: float = 2.0
    #: Trend: price vs this SMA (in sessions) and the SMA's slope.
    sma_sessions: int = 20
    sma_slope_lookback: int = 5


@dataclass(frozen=True, slots=True)
class SweepConfig:
    """How the macro/global sweep is fetched."""

    #: Yahoo intraday bar size and range. 15-minute bars over a month give
    #: twenty-odd sessions of same-window changes for the z-score.
    yahoo_interval: str = "15m"
    yahoo_range: str = "1mo"
    concurrency: int = 6


#: Index spot series on Yahoo, for previous-day OHLC, realised volatility and
#: the NIFTY gap history behind the adaptive weights.
INDEX_YAHOO: Final[dict[str, str]] = {"NIFTY": "^NSEI", "SENSEX": "^BSESN"}
#: The ADRs' home listings. An ADR's move since its last US close already
#: holds the India session that followed it; subtracting the stock's own day
#: leaves only what happened after India closed.
ADR_LOCAL_YAHOO: Final[dict[str, str]] = {
    "HDFCBANK": "HDFCBANK.NS",
    "ICICIBANK": "ICICIBANK.NS",
    "INFY": "INFY.NS",
    "WIPRO": "WIPRO.NS",
}


@dataclass(frozen=True, slots=True)
class DailyConfig:
    """Daily bars: trend, danger zones, OHLC levels, realised volatility."""

    yahoo_range: str = "5y"
    #: Indicators whose daily closes are kept. The five scored macro inputs
    #: plus India VIX (volatility percentile).
    indicator_keys: tuple[str, ...] = ("BRENT", "US10Y", "US5Y", "USDINR", "DXY", "INDIAVIX")
    #: Older than this and the next sweep refreshes them first.
    refresh_after_hours: float = 6.0


@dataclass(frozen=True, slots=True)
class MacroConfig:
    """Macro Pressure Index (SPEC §5.B). Starting values, to be calibrated."""

    #: Base weights of the five scored inputs. The spec's remaining 15%
    #: ("context": 2Y, USD/JPY, gold, copper) feeds regimes and alerts, not
    #: the sum, so the five are renormalised to 1.
    base_weights: tuple[tuple[str, float], ...] = (
        ("BRENT", 0.25),
        ("US10Y", 0.20),
        ("USDINR", 0.20),
        ("US5Y", 0.10),
        ("DXY", 0.10),
    )
    change_weight: float = 0.60
    trend_weight: float = 0.25
    danger_weight: float = 0.15
    #: The indicator score that maps to ±100. A full -2 change with a
    #: bearish trend is 1.45; danger only ever subtracts.
    full_scale: float = 1.45
    strong: float = 50.0
    mild: float = 15.0
    #: "Up" / "down" for a regime test: S&P future, gold, copper (in %).
    risk_flat_pct: float = 0.20
    #: Danger zones.
    brent_danger_level: float = 90.0
    usdinr_ath_tolerance_pct: float = 0.30
    high_lookback_sessions: int = 60
    #: Alerts.
    yen_carry_pct: float = -1.5
    crude_shock_pct: float = 2.0
    front_end_z: float = 2.0
    #: FII predictor: sum of DXY + US10Y + USD/INR change scores (-6..+6).
    fii_threshold: int = 2


@dataclass(frozen=True, slots=True)
class AdaptiveConfig:
    """Nightly weights from the 20-session correlation with NIFTY's next gap."""

    sessions: int = 20
    min_samples: int = 10


@dataclass(frozen=True, slots=True)
class VolatilityConfig:
    trading_days: int = 252
    realised_sessions: int = 5
    #: Realised / implied below this is RICH (options expensive), above
    #: ``cheap_ratio`` CHEAP. Implied is the chain's ATM IV when a fresh live
    #: chain exists, else India VIX.
    rich_ratio: float = 0.80
    cheap_ratio: float = 1.20
    #: India VIX percentile over this many sessions.
    percentile_sessions: int = 252
    #: The last VIX print may be this old (a long weekend) and still be used.
    max_age_days: int = 4
    #: Term structure: monthly minus weekly ATM IV beyond this is not FLAT.
    term_flat_points: float = 0.5


@dataclass(frozen=True, slots=True)
class GammaConfig:
    """Gamma Map (SPEC §5.E). Starting values, to be calibrated."""

    #: Strikes either side of ATM kept in a stored snapshot.
    store_strikes: int = 60
    #: Strikes either side of ATM in the exposure profile.
    profile_strikes: int = 25
    #: The flip is searched over strikes within this % of spot.
    flip_range_pct: float = 3.0
    #: Spot within this % of the flip is AT_FLIP: the regime is in transition.
    flip_neutral_pct: float = 0.1
    #: "Near ATM" for PCR and the OI build-up.
    near_strikes: int = 5
    #: In session a chain older than this is stale; outside it a chain must
    #: be taken at or after the last 15:30 close (less ``close_grace``).
    live_max_age_minutes: int = 30
    close_grace_minutes: int = 10
    #: PCR (near ATM) → -2..+2: at or below / above these.
    pcr_bands: tuple[float, float, float, float] = (0.7, 0.9, 1.1, 1.3)
    #: Max-pain pull: % distance that scores ±1 (±2 at double).
    max_pain_unit_pct: float = 0.5
    #: Component weights: (pcr, oi build-up, wall position, max-pain pull).
    weights_normal: tuple[float, float, float, float] = (0.30, 0.25, 0.25, 0.20)
    weights_expiry: tuple[float, float, float, float] = (0.20, 0.20, 0.20, 0.40)
    #: Expiry day: spot this close to max pain (%) raises a pin alert.
    pin_alert_pct: float = 0.5


@dataclass(frozen=True, slots=True)
class GlobalGroup:
    """One Global Pulse group (SPEC §5.A): its members, weight and band."""

    name: str
    keys: tuple[str, ...]
    weight: float
    #: % move: within ``flat`` scores 0, within ``strong`` ±1, beyond ±2.
    band: BandTable
    #: Risk-on when the group goes up (False for gold).
    up_is_risk_on: bool = True


@dataclass(frozen=True, slots=True)
class GlobalConfig:
    groups: tuple[GlobalGroup, ...] = (
        GlobalGroup("US cash", ("SPX", "NASDAQ"), 0.20, BandTable(0.3, 1.0)),
        GlobalGroup("US futures", ("ES", "NQ"), 0.20, BandTable(0.25, 0.8)),
        GlobalGroup("Asia", ("NIKKEI", "KOSPI", "HSI"), 0.15, BandTable(0.4, 1.2)),
        GlobalGroup(
            "ADRs", ("ADR_HDB", "ADR_IBN", "ADR_INFY", "ADR_WIT"), 0.15, BandTable(0.4, 1.2)
        ),
        GlobalGroup("Gold", ("GOLD",), 0.05, BandTable(0.4, 1.2), up_is_risk_on=False),
        GlobalGroup("Copper", ("COPPER",), 0.05, BandTable(0.5, 1.5)),
        GlobalGroup("China/HK tech", ("HKTECH",), 0.05, BandTable(0.7, 2.0)),
    )
    #: US VIX (15% weight): level and change together.
    vix_weight: float = 0.15
    vix_calm: float = 15.0
    vix_stressed: float = 20.0
    vix_alert: float = 25.0
    #: Alerts (SPEC §5.A).
    es_alert_pct: float = -1.5
    nikkei_alert_pct: float = -3.0
    #: Bands on the -100..+100 score.
    strong: float = 50.0
    mild: float = 15.0


@dataclass(frozen=True, slots=True)
class GapConfig:
    """Gap Engine (SPEC §5.C). Starting values, to be calibrated."""

    #: Blend weights; a missing estimate's weight is shared out.
    weight_gift: float = 0.6
    weight_adr: float = 0.2
    weight_macro: float = 0.2
    #: MPI → gap %: an MPI of +100 implies this % (uncalibrated until the
    #: Phase 8 regression replaces it).
    macro_pct_per_100: float = 0.4
    #: The range never narrows below ± this % of the previous close.
    min_range_pct: float = 0.1
    #: Gap buckets (SPEC): flat <= 0.2%, moderate <= 0.6%, large beyond.
    flat_pct: float = 0.2
    large_pct: float = 0.6
    #: Gap % that scores ±100 for the Master Bias.
    full_scale_pct: float = 0.8
    #: GIFT older than this is not used.
    gift_max_age_minutes: int = 45
    #: Sessions of GIFT-at-close basis behind the fallback premium.
    basis_sessions: int = 10
    #: Top heavyweights captured pre-open.
    heavyweights: int = 10
    #: Daily bars behind the gap-bucket odds (5 years).
    stats_sessions: int = 1250


@dataclass(frozen=True, slots=True)
class FlowConfig:
    """Flow & Positioning (SPEC §5.G). Starting values, to be calibrated."""

    weight_cash: float = 0.4
    weight_futures: float = 0.3
    weight_buildup: float = 0.3
    #: FII cash net (crore): within ``flat`` 0, within ``strong`` ±1, beyond ±2.
    cash_band: BandTable = field(default_factory=lambda: BandTable(500.0, 2000.0))
    #: Day change in FII net index-futures contracts.
    futures_band: BandTable = field(default_factory=lambda: BandTable(5000.0, 15000.0))
    #: Percentile beyond which positioning is flagged as a contrarian extreme.
    extreme_percentile: float = 90.0
    percentile_sessions: int = 250
    #: Fewer stored sessions than this and no percentile (or extreme) is
    #: claimed: a rank among a handful of days means nothing.
    min_percentile_sessions: int = 60
    #: Flows older than this many trading sessions before the session ahead are stale.
    max_lag_sessions: int = 1


@dataclass(frozen=True, slots=True)
class EventConfig:
    """Event Radar (SPEC §5.H)."""

    #: Calendar currencies kept from the weekly feed.
    currencies: tuple[str, ...] = ("USD", "JPY", "CNY", "EUR", "INR", "All")
    #: Heavyweights whose results make a day HIGH risk (top N by weight).
    heavyweight_results: int = 10
    #: Headlines shown, and how far back they count.
    top_headlines: int = 5
    headline_hours: int = 18
    #: Unscored headlines sent to the scorer per sweep.
    score_batch: int = 25
    #: Upcoming events listed.
    horizon_days: int = 7


@dataclass(frozen=True, slots=True)
class LevelConfig:
    #: Levels closer than this (% of price) merge into one ladder zone.
    merge_pct: float = 0.10
    #: CPR width as % of the pivot. Uncalibrated starting points.
    cpr_narrow_pct: float = 0.20
    cpr_wide_pct: float = 0.50


@dataclass(frozen=True, slots=True)
class ProfileConfig:
    """Market profile from 1-minute bars (SPEC §5.F). Index bars carry no
    volume, so the profile is time at price (TPO): each minute adds one unit
    spread over the price buckets its range covers."""

    #: Price bucket per underlying, in index points.
    tick: tuple[tuple[str, float], ...] = (("NIFTY", 5.0), ("SENSEX", 20.0))
    #: Share of the time that makes the value area.
    value_area: float = 0.70
    #: Initial balance: the first hour.
    ib_minutes: int = 60
    #: Naked POCs are looked for among this many previous sessions.
    naked_lookback: int = 10
    #: POC position in the range (0 = low, 1 = high) for the P / b shapes.
    shape_p_from: float = 0.6
    shape_b_below: float = 0.4

    def tick_for(self, underlying: str) -> float:
        return dict(self.tick).get(underlying, 5.0)


@dataclass(frozen=True, slots=True)
class DayTypeConfig:
    """Day-Type Predictor (SPEC §5.I). Starting values, to be calibrated."""

    #: TREND closes in the top or bottom share of the range; RANGE in the middle.
    trend_close_share: float = 0.20
    range_middle_share: float = 0.60
    #: India VIX buckets (the previous close): low below, high above.
    vix_low: float = 13.0
    vix_high: float = 18.0
    #: Fewer exact matches than this and features are relaxed, then k-NN.
    min_matches: int = 30
    knn: int = 30
    #: Weekly expiry weekday per underlying, by effective date (Mon=0).
    #: Approximate: a holiday moves an expiry a day earlier.
    expiry_schedule: tuple[tuple[str, date, int], ...] = (
        ("NIFTY", date(2000, 1, 1), 3),
        ("NIFTY", date(2025, 9, 1), 1),
        ("SENSEX", date(2000, 1, 1), 4),
        ("SENSEX", date(2025, 1, 1), 1),
        ("SENSEX", date(2025, 9, 1), 3),
    )
    #: The backfill reaches this many years back.
    history_years: int = 5

    def expiry_weekday(self, underlying: str, day: date) -> int | None:
        found: int | None = None
        for name, start, weekday in self.expiry_schedule:
            if name == underlying and start <= day:
                found = weekday
        return found


@dataclass(frozen=True, slots=True)
class BiasConfig:
    """Master Bias (SPEC §5.J). Weights per module, normal and expiry day."""

    weights_normal: tuple[tuple[str, float], ...] = (
        ("gamma", 0.25),
        ("gap", 0.20),
        ("macro", 0.20),
        ("structure", 0.15),
        ("flow", 0.10),
        ("global", 0.10),
    )
    weights_expiry: tuple[tuple[str, float], ...] = (
        ("gamma", 0.35),
        ("gap", 0.15),
        ("macro", 0.15),
        ("structure", 0.15),
        ("flow", 0.10),
        ("global", 0.10),
    )
    strong: float = 50.0
    mild: float = 15.0
    #: Confidence penalties (start at 10, floor 1).
    disagree_over: int = 2
    small_sample: int = 50
    #: Structure lean: expected open against the CPR and previous value area.
    structure_cpr_points: float = 50.0
    structure_value_points: float = 50.0


@dataclass(frozen=True, slots=True)
class SittConfig:
    readings: ReadingConfig = field(default_factory=ReadingConfig)
    sweep: SweepConfig = field(default_factory=SweepConfig)
    daily: DailyConfig = field(default_factory=DailyConfig)
    macro: MacroConfig = field(default_factory=MacroConfig)
    adaptive: AdaptiveConfig = field(default_factory=AdaptiveConfig)
    volatility: VolatilityConfig = field(default_factory=VolatilityConfig)
    levels: LevelConfig = field(default_factory=LevelConfig)
    gamma: GammaConfig = field(default_factory=GammaConfig)
    global_pulse: GlobalConfig = field(default_factory=GlobalConfig)
    gap: GapConfig = field(default_factory=GapConfig)
    flow: FlowConfig = field(default_factory=FlowConfig)
    events: EventConfig = field(default_factory=EventConfig)
    profile: ProfileConfig = field(default_factory=ProfileConfig)
    daytype: DayTypeConfig = field(default_factory=DayTypeConfig)
    bias: BiasConfig = field(default_factory=BiasConfig)
    #: NSE trading holidays. Empty until a verified list is loaded: the
    #: exchange publishes it yearly and it must not be guessed. Until then a
    #: holiday is treated as a trading day (AGENTS.md open item 4).
    holidays: frozenset[date] = frozenset()


DEFAULT_CONFIG: Final = SittConfig()
