# SITT — Super Intelligence Trade Terminal: specification (adapted to ChartNexus)

Source: the owner's "Chart Nexus Intelligence Terminal (CIT)" master prompt, adapted per
[ADR 0003](../adr/0003-sitt-terminal.md). Paths and folders are in [STRUCTURE.md](STRUCTURE.md).
Removed from the source spec: the Discipline Guard (§5.M), the trade log and trades-vs-plan,
and order or position polling. SITT never reads or touches the broker account.

## 1. Mission

A NIFTY + SENSEX terminal for one trader who buys weekly options (normally 1 lot).

- **Pre-market (06:30–09:15 IST)** answers five questions:
  1. Where will it open (gap, direction, driver)?
  2. What kind of day is it likely to be (trend / range / trap, with historical odds)?
  3. Which levels matter?
  4. What are the three if/then scenarios?
  5. When should he not trade?
- **Live (09:15–15:30)** confirms or kills scenarios and sends Telegram alerts.
- **Review (after 15:30)** grades the predictions and stores accuracy so the weights can adapt.

## 2. Principles

1. **Signal only.** SITT never places, modifies or cancels orders, and never reads orders or positions. An architecture test enforces this.
2. **Numbers first, AI second.** Engines are deterministic. The LLM only interprets the snapshot. A validator rejects any number, strike or level that isn't in the snapshot.
3. **Common scale.** Indicator scores are −2..+2. Module scores are −100..+100. Both feed the Master Bias.
4. **Fail soft, never lie.** Missing or stale input → STALE badge, module excluded from the Master Bias, confidence drops. Mock data counts as stale.
5. **Pure engines.** `compute(inputs) -> ModuleResult`, no I/O, so the same code runs on backfilled history.
6. **IST at the edges, UTC in the DB.** Market hours 09:15–15:30, pre-open 09:00–09:08.
7. **No new secrets.** The LLM uses the owner's AI Settings key. Telegram uses the owner's Trade Buddy channel.
8. **Thresholds and weights are config** (`domain/config.py`). Learned weights are versioned in the DB.

## 3. Page

**Modes.** PRE-MARKET / LIVE / REVIEW switch automatically with the clock, and can also be switched by hand. A date picker opens any past day read-only.

**Layout** (dense, dark, Bloomberg-like):
- **Header:** feed-health dots per source, countdown to 09:15, mode switch, NIFTY/SENSEX toggle, Master Bias with label and confidence.
- **Ticker strip:** every macro/global input as a chip. A chip flashes when its move is beyond 2σ.
- **Cards:** one per module. Clicking a card opens a right drawer with the chart, raw numbers, formula, timestamp, source and historical hit rate.
- **Readiness checklist** in pre-market.
- **About drawer** with the honest limits (§10).

**Workflow:**

| Time | What happens |
|---|---|
| 08:30 | Telegram "log in to Kite" if the token is invalid |
| 08:50 | Brief v1 |
| Before 09:08 | LOCK PLAN: choose scenarios, max daily loss, max trades (stored only, for review) |
| 09:08 | Final brief; changed lines turn amber; Telegram push |
| 09:15 | LIVE |
| 15:30 | REVIEW |
| 15:45 | Telegram summary |

Keyboard: `1`/`2`/`3` modes, `N`/`S` index, `L` lock plan, `/` Ask Cortex, `Esc` close drawer.

## 4. Daily cycle (IST slots; weekdays, skipping NSE holidays; every slot idempotent and logged in `sitt_job_runs`)

| Slot | Job |
|---|---|
| `night_batch` 16:00–20:00 | NSE EOD (bhavcopy, FII/DII, participant OI); previous-day profile, naked POCs, CPR, pivots, PDH/PDL; label the day; next-day day-type odds; grading; adaptive-weight update |
| `global_sweep` 06:30, then every 15 min until 09:15 | Global + macro readings, headlines → Global Pulse, Macro, Gap v0 |
| `login_alert` 08:30 | Telegram if Kite isn't connected |
| `options_engine` 08:45 | NIFTY + SENSEX weekly chains → greeks, GEX, flip, walls, max pain, PCR, skew, straddle move |
| `brief_v1` 08:50 | Master Bias + AI Brief v1 |
| `preopen_capture` 09:00–09:08, every 30 s | Equilibrium prices for the indices and the top-10 heavyweights → actual gap + contributions |
| `brief_final` 09:08 | Recompute everything + final brief + Telegram |
| `live_engine` 09:15–15:30 | Ticks → ladder price, opening type, scenario tracker, live gamma every 5 min, intraday macro shocks |
| `review` 15:30+ | Grading rows; 15:45 Telegram summary |

## 5. Modules

Every engine returns a `ModuleResult`:

```
module, trade_date, run_slot, underlying,
score (−100..+100 | None when stale), label, confidence (0..1), stale, data_ts,
items[] (card rows), levels[] (for the ladder), alerts[], payload (drawer detail)
```

### A. Global Pulse → Global Risk Score (−100 risk-off … +100 risk-on)

| Input | Measure | Risk-on | Weight |
|---|---|---|---|
| S&P 500, Nasdaq | % since India's previous 15:30 IST close | up | 20% |
| ES, NQ futures | live % at sweep | up | 20% |
| US VIX | level + change | < 15 and falling | 15% |
| Nikkei, Kospi, Hang Seng | % from their open | up | 15% |
| ADRs HDB, IBN, INFY, WIT | % × Nifty weight | up | 15% |
| Gold | % | flat/down | 5% |
| Copper | % | up | 5% |
| China/HK tech | % | up | 5% |

Alerts: US VIX > 25; S&P futures < −1.5% overnight; Nikkei < −3% (possible carry unwind).
Reuses `global_markets` quotes/handoff where they already exist.

### B. Macro Intelligence → Macro Pressure Index (MPI, −100..+100)

Core rule: crude up, US yields up and USD/INR up are bearish; the opposite is bullish.

| Indicator | Up = | Base weight |
|---|---|---|
| Brent | bearish | 25% |
| US 10Y | bearish | 20% |
| USD/INR | bearish | 20% |
| US 5Y | bearish | 10% |
| DXY | bearish | 10% |
| Context: US 2Y, India 10Y, USD/JPY, gold, copper | — | 15% (regime checks / alerts) |

Four readings per indicator; never score a raw price:
- **chg_since_close:** the change since NIFTY's 15:30 IST close. Yields in bp, others in %.
- **zscore:** vs the same-window change over the last 20 sessions.
- **trend:** vs the 20-day SMA and its slope → −1/0/+1 (bearish negative).
- **danger:** structural zone → −1/0. Examples: Brent > $90, USD/INR at or near its ATH, US10Y above its 60-day high.

Change-score tables (defaults, to be calibrated):

| Indicator | −2 | −1 | 0 | +1 | +2 |
|---|---|---|---|---|---|
| Brent % | > +2.0 | +0.75..+2.0 | ±0.75 | −0.75..−2.0 | < −2.0 |
| US10Y/US5Y bp | > +8 | +3..+8 | ±3 | −3..−8 | < −8 |
| USD/INR % | > +0.30 | +0.10..+0.30 | ±0.10 | −0.10..−0.30 | < −0.30 |
| DXY % | > +0.5 | +0.2..+0.5 | ±0.2 | −0.2..−0.5 | < −0.5 |

`indicator = (change_score×0.60 + trend×0.25 + danger×0.15) × regime_multiplier × adaptive_weight`.
MPI is the weighted sum rescaled to −100..+100.
Labels: ≥ +50 STRONG TAILWIND · +15..+50 MILD TAILWIND · ±15 NEUTRAL · −50..−15 MILD HEADWIND · ≤ −50 STRONG HEADWIND.

**Regimes:**
- **Yields vs S&P:**
  - up/down → INFLATION_SCARE ×1.0
  - up/up → GROWTH_OPTIMISM ×0.5
  - down/up → GOLDILOCKS (full bullish)
  - down/down → RECESSION_FEAR (sign inverted)
- **Curve:**
  - BEAR_STEEPENING (bearish)
  - BEAR_FLATTENING (bearish)
  - BULL_STEEPENING (bullish)
  - BULL_FLATTENING (mixed)
  - FRONT_END_SPIKE (2Y/5Y z > 2 alone → alert)
- **Crude:**
  - up + S&P down + gold up → SUPPLY_SHOCK ×1.0
  - up + S&P up + copper up → DEMAND_LED ×0.5
- **Rupee:**
  - USDINR up + DXY up → GLOBAL_USD ×1.0
  - USDINR up + DXY flat/down → INDIA_SPECIFIC ×1.5 + alert

**Adaptive weights (nightly):** 20-session correlation of each indicator's chg_since_close with NIFTY's next gap %. `w = base × (0.5 + |corr|)`, renormalised. "Driver of the week" is the indicator with the highest |corr|.

**Sector map (static):**
- Crude up hurts OMCs, paints, aviation, tyres, FMCG, and helps ONGC and Oil India.
- A weak rupee hurts importers, OMCs and banks, and helps IT and pharma exporters.
- US yields up hurts financials and high-valuation stocks. US yields down helps banks, NBFCs, realty and growth stocks.

**Alerts:**
- Yen carry unwind (USD/JPY < −1.5% or a Japan 10Y spike)
- India 10Y > +5 bp
- Crude intraday move > 2% in market hours
- USD/INR at a new ATH

**FII Flow Predictor:** DXY + US10Y + USDINR scores → FII_BUYERS / NEUTRAL / FII_SELLERS. Graded against the actual NSE FII cash figure in the evening.

### C. Gap Engine → expected open ± range

- **GIFT fair-value gap:** GIFT − prev_close − normal premium (trailing median basis). Uses the existing NSEIX GIFT source.
- **ADR-implied:** Σ(ADR % × Nifty weight) × index.
- **Macro-implied:** MPI → points, through a regression fitted on history.
- **Blend** with config weights. The range is the spread between the three (minimum ±0.1%).
- **Pre-open:** the equilibrium price is the actual open. Top-10 heavyweight equilibrium % × weight gives the points contribution.
- **Gap-bucket statistics** (flat ≤ 0.2%, moderate 0.2–0.6%, large > 0.6%): P(filled by 10:30), P(filled by close), P(continuation).

### D. Volatility Lab

- VIX expected move = spot × VIX/100/√252 → 1σ and 2σ bands (go to the ladder).
- Straddle implied move = ATM CE + PE, scaled to 1 day by √DTE.
- Realised (5 days) vs implied → CHEAP / FAIR / RICH.
- 25Δ skew and its change vs yesterday.
- Weekly vs monthly ATM IV (term structure).

### E. Gamma Map

Reuses `options_analytics` (`gex_math`, `greeks_math`, `oi_math`), for NIFTY (NFO) and SENSEX (BFO).
- GEX per strike = gamma × OI × lot × spot² × 0.01; calls +, puts −.
- Gamma flip: total GEX = 0 across a ±3% spot grid.
- Regime: above the flip with total GEX > 0 → LONG_GAMMA (pin/range); otherwise SHORT_GAMMA (trend).
- Call and put walls, with OI change since yesterday.
- Max pain and its distance from spot.
- PCR overall and near ATM (±5 strikes).
- Expiry-day pin/magnet read.
- Symbols always come from the instruments dump, never hard-coded.
- The UI notes that the dealer-positioning assumption is approximate in India.

### F. Market Structure + Level Ladder

- Previous-day volume profile from 1-minute bars: POC, VAH/VAL (70%), shape P/b/D/TREND.
- Naked POCs (last 10 sessions).
- CPR: P = (H+L+C)/3, BC = (H+L)/2, TC = 2P − BC. Width → NARROW / NORMAL / WIDE.
- Pivots R1–R3/S1–S3, PDH/PDL, previous week high/low, poor highs/lows, single prints.
- **Ladder:** merge levels from C, D, E and F. Levels within 0.1% become one zone. Strength = number of distinct sources. In LIVE mode a price marker moves along it.

### G. Flow & Positioning

- FII/DII cash: net, 5-day sum, streak.
- Participant OI: FII index-futures long/short ratio and net index options, as a 1-year percentile (extremes flagged as contrarian).
- Futures OI build-up from `futures_analytics`.
- FII predictor vs actual.

### H. Event Radar

- **Calendar:** RBI, US CPI/FOMC/NFP, India CPI/GDP, heavyweight results, expiry days, holidays.
- **RSS headlines:** the owner's LLM scores each one (impact, direction, one-line reason). Show the top 5.
- **Event risk** LOW/MED/HIGH. HIGH lowers confidence and adds "reduce size / skip first hour".

### I. Day-Type Predictor (no AI)

On the backfilled 1-minute NIFTY history:

**Labels:**
- TREND: close in the top or bottom 20% of the range AND range > 1σ.
- RANGE: range < 1σ AND close in the middle 60%.
- TRAP: breaks the first-hour range one way and closes beyond the other side.

Also recorded per day: gap_filled_1030, gap_filled_close, up_close, range_pct.

**Features:** gap bucket, VIX bucket, CPR width, gamma regime (when available), previous-day profile shape, MPI bucket, Global Risk bucket, expiry flag, event risk.

**Matching:** exact bucket match. With fewer than 30 matches, relax features in a fixed order, then use k-NN.

**Output:** P(trend/range/trap), P(gap fill by 10:30), P(up close), median range %, sample size, matched dates.

### J. Master Bias

| Component | Normal | Expiry |
|---|---|---|
| Gamma/OI (E) | 25% | 35% |
| Gap (C) | 20% | 15% |
| Macro (B) | 20% | 15% |
| Structure (F) | 15% | 15% |
| Flow (G) | 10% | 10% |
| Global (A) | 10% | 10% |

Stale modules are dropped and the weights renormalised.

**Confidence (1–10):** start at 10, then:
- −2 if more than 2 modules disagree with the sign
- −2 if event risk is HIGH
- −1 per stale module
- −1 if the day-type sample is under 50

**Labels:** ≥ +50 STRONG BULL · +15..+50 MILD BULL · ±15 NEUTRAL · −50..−15 MILD BEAR · ≤ −50 STRONG BEAR.

Weights are re-tuned monthly from hit rates and versioned. A new version is used only after the owner approves it.

### K. AI Morning Brief + Ask Cortex

- **Snapshot** = all ModuleResults + ladder + Master Bias + Day-Type + locked rules.
- **System prompt** = the owner's TRIX skill text (a prompt file), plus "use ONLY numbers in the snapshot; output strictly the schema".
- **Output:** `bias{label, confidence, reasons[]}`, `day_character{label, why}`, `key_levels[]`, `scenarios[]`, `no_trade_conditions[]`, `rule_of_the_day`. Each scenario has `{id, name, trigger, confirm_after, instrument, entry, sl, t1, t2, invalidation}`, plus a structured trigger for the live tracker.
- **Validator:** every price, strike or level must be in the snapshot, within ladder tolerance, or a listed strike. On failure, re-ask once with the errors. If it fails again, grey out the flagged items.
- **Versions:** v1 (08:50) and final (09:08), with the diff highlighted.
- **Ask Cortex:** chat with selectable skills (TRIX, Hema, NIFTY OI, SENSEX OI, price action). Every message carries the latest snapshot. History is kept per day.

### L. Live Confirmation (09:15+)

- **Opening type** (Dalton, first 15–30 one-minute bars vs the previous value area): OPEN_DRIVE, OPEN_TEST_DRIVE, OPEN_REJECTION_REVERSE, OPEN_AUCTION.
- **Scenario tracker:** GREY → AMBER (trigger touched) → GREEN (confirmed after `confirm_after`) or INVALIDATED. Triggers are structured at brief time; free text is never parsed at runtime.
- **Live inputs:** VWAP position, India VIX change, OI change at walls, live gamma every 5 minutes, initial balance high/low.
- **Telegram** on GREEN and INVALIDATED.

### N. Journal & Accuracy (Review)

- **Grading:** predicted bias sign vs the close direction, 1σ band vs the actual high/low, day type vs the label, gap forecast vs the actual open. Each becomes a hit/miss row in `sitt_accuracy`.
- **Module scorecard:** 20-day and 100-day hit rates.
- **Monthly reweight proposal:** a new `sitt_weights` version that the owner approves in the UI.

### O. Telegram (owner's channel, rate-limited, de-duplicated)

- 08:30 login prompt
- 09:08 final brief
- Scenario confirmed or invalidated
- Macro shocks: crude > 2%, USDINR record, US10Y 2σ, carry unwind
- 15:45 summary: accuracy + bias vs reality

## 6. Data sources

| Data | Primary | Fallback |
|---|---|---|
| Spot, futures, chains, India VIX, 1-minute history | `find_market_feed()` (Kite) | FYERS → mock (shown STALE) |
| USD/INR | Kite CDS futures (from 09:00) | Yahoo `INR=X` |
| Brent | Yahoo `BZ=F` | MCX crude |
| US 2Y/5Y/10Y | Yahoo (`^FVX`, `^TNX`, 2Y) | FRED DGS2/5/10 (EOD) |
| DXY, VIX, gold, copper, USDJPY, S&P/Nasdaq + futures, Asia, ADRs | Yahoo | — |
| GIFT Nifty | existing NSEIX source | NIFTY futures pre-open |
| FII/DII, participant OI, bhavcopy | NSE archives (headers, cookies, backoff, cache) | manual CSV upload |
| News | RSS (list in config) | — |

Every collector has a timeout, retry with backoff and a freshness limit, and publishes its health to Redis `cn:sitt:health:{source}`.

## 7. API and realtime

`/api/v1/sitt` (any signed-in user; `POST /jobs/{slot}/run` admin and local only):
- `GET /snapshot?date&underlying`
- `GET /modules/{name}`
- `GET /levels`
- `GET /health`
- `GET /briefs/{version}`
- `POST /plan/lock`
- `POST /ask`
- `GET /journal?from&to`
- `POST /weights/{version}/approve`
- `POST /jobs/{slot}/run` (local only)

Realtime topic `sitt:{UNDERLYING}` carries the events `module`, `scenario`, `alert`, `health` and `price`.

## 8. Testing

- An engine unit test with fixed fixtures for each piece: scoring tables, regimes, MPI, GEX + flip on a synthetic chain, max pain, CPR, POC/VA, day labelling, bias combination, confidence.
- Validator tests (invented strikes and levels are rejected).
- An architecture test: no order, portfolio, position, margin or GTT path under SITT.
- Collector tests with mocked HTTP (no live calls in CI).

## 9. Phases (stop and report after each)

| Phase | Scope |
|---|---|
| 0 | Docs + ADR |
| 1 | Foundation |
| 2 | Macro + Volatility + Ladder v1 |
| 3 | Gamma Map |
| 4 | Gap + Global + Flow + Events |
| 5 | Structure + Day-Type + Kite backfill |
| 6 | Master Bias + AI Brief + Ask Cortex |
| 7 | Live Confirmation |
| 8 | Journal + Review |

## 10. Honest limits (About drawer)

- The direction bias is expected to be right only about 55–60% of the time. The edge is in range, day type, levels and discipline.
- Macro relationships drift, which is why the weights adapt and the regimes are checked.
- GIFT, NSE archives and Yahoo are unofficial and fail soft.
- Thresholds are starting values until they're calibrated on the backfilled history.
- The GEX dealer assumption is approximate in India.
- The Kite session expires at about 06:00 IST every day.
- This is decision support, not financial advice. SITT never trades.
