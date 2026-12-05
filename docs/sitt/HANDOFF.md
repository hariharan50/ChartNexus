# SITT — handoff

Update this file at the end of every phase.

## Current phase

**SITT is complete at Phase 6 (2026-12-05).** The owner dropped Phases 7 and 8 (Live Confirmation, Journal + Review). Committed as `bca086e` and pushed to `origin` and `backup`.

- **UI (2026-12-05):** restyled to the owner's mockup: one framed header (title, session, feed dots, pill switches, countdown pill), a large Master Bias bar (score, gradient meter, label, confidence and likely day type; click for the breakdown), an inverted ticker strip. Cards sit in four labelled sections (Overnight & macro, Options & volatility, Price structure, Flows & news), each card in the same shape (title row, score + label, confidence bar, aligned label/value table); the Level Ladder and Readiness stay in view on the right. The page uses a slightly larger text scale than the rest of the app (`route.module.css`), with compact spacing.

- **Owner decisions (2026-12-05): SITT has no AI, no alerts and no per-user data.** The AI brief, Ask Cortex, LLM headline scoring, `CN_SITT_OWNER_EMAIL`, SITT's Telegram alerts and the Lock Plan were removed before commit. Telegram and AI models stay everywhere else in ChartNexus (Trade Buddy, AI Console, MME100 and so on).
- **Freshness fix (2026-12-05):** `readings.is_current`: while India is shut, a print after India's last close stays current (weekends, and US-hours series every pre-market). Six dev-DB rows from the 10:12 sweep had their stored `stale` flag recomputed under the new rule (BRENT, DXY, NQ, GOLD, COPPER, ES at 03:29 IST).
- Phase 6 adds no table; the DB head stays `3d7b1e5f2c84`. The snapshot starts with a `bias` module.
- **Live (Sat 5 Dec, for Mon 7 Dec):** NIFTY STRONG BULL +55, SENSEX MILD BULL +41, both 8/10.
- **Not yet observed:** the Phase 5 backfill (Kite expired).

## Done

### Phase 0: docs + ADR
[ADR 0003](../adr/0003-sitt-terminal.md), [SPEC](SPEC.md), [DECISIONS](DECISIONS.md), [STRUCTURE](STRUCTURE.md).

### Phase 1: foundation

**Backend**
- `contexts/sitt/domain`:
  - `config.py`: 13 indicators, MPI score tables, reading and sweep settings
  - `result.py`: `ModuleResult`
  - `scoring.py`: band score, rescale, z-score, SMA trend
  - `clock.py`: trading days, India close, mode, next bell
  - `schedule.py`: slot table, `next_firing`
  - `readings.py`: change since 15:30 IST, same-window z-score over 20 sessions
  - `health.py`
- `contexts/sitt/application`:
  - `collect.py` (`CollectMacro`, fail-soft with fallback)
  - `overview.py` (`GetOverview`: staleness decided at read time)
  - `jobs.py` (`run_logged`)
- `contexts/sitt/api`: `GET /api/v1/sitt/overview` and `POST /api/v1/sitt/jobs/{job}/run` (local only). The overview is open to every signed-in user. The manual job route is admin-only, with the role re-read from Postgres on every request.
- `infrastructure/sitt`:
  - Yahoo intraday series (15-minute bars, 1 month)
  - FRED end-of-day yields as the fallback
  - Redis feed health `cn:sitt:health:*`
  - Broker connection probe (reads connection rows only)
  - `build_sitt.py` bridge
- Migration `0e03cb72b6cd`: `sitt_bars_1m`, `sitt_macro_readings`, `sitt_module_scores`, `sitt_job_runs`.
- `entrypoints/sitt_runtime.py` (in-process locally) and `chartnexus-sitt [run-slot <slot>]`.
- Settings: `CN_SITT_ENABLED`, `CN_SITT_IN_PROCESS`, `CN_SITT_SWEEP_ON_START`, `CN_SITT_REQUEST_TIMEOUT_SECONDS`.
- Tests:
  - 53 SITT unit tests
  - parser tests against a real Yahoo payload
  - `tests/architecture/test_sitt_no_orders.py`
  - integration test `test_sitt_api.py` (signed out → 401, any user → 200, manual job → 403 for a normal user, 404 for an unknown job)

**Frontend**
- `/sitt` shell:
  - Header: feed dots (Kite, Fyers, Global, FRED), mode switch that follows the IST clock or a manual pick, NIFTY/SENSEX toggle, countdown to 09:15, Master Bias placeholder.
  - Macro ticker: green = helps Indian equities, red = hurts them, grey = stale. A fresh move of 2σ or more pulses.
  - Readiness checklist.
- Keys: `1`/`2`/`3` switch mode, `N`/`S` switch index.
- The menu entry and the page are open to every signed-in user.
- `lib/contexts/sitt/{types,api,queries,format}.ts` and the `sitt-format` vitest.

## Deferred from the Phase 1 plan (and why)

- **Realtime topic `sitt:{UNDERLYING}`.** In Phase 1 nothing changes faster than the 15-minute sweep, so the page polls every 30 s. Phase 7 was dropped by the owner, so the topic is not planned.
- **`CN_SITT_OWNER_EMAIL`.** Nothing uses the owner's LLM key or Telegram channel until Phase 6/7, so it's added then.
- **Production deploy** (a `chartnexus-sitt` service in `compose.prod.yml`, `x-backend-env`). This needs a reading of the production runbooks. It's planned before SITT is used outside local.

### Phase 2: Macro + Volatility + Level Ladder v1

**Backend**
- `domain/engines/macro.py`: the MPI.
  - Change band ×0.60, trend ×0.25, danger ×0.15, times the regime multiplier, times the weight.
  - Regimes: yields vs S&P, curve, crude, rupee.
  - Sector map, alerts (yen carry, crude shock, USD/INR high, India-specific rupee, front-end spike), and the FII predictor (ungraded).
- `domain/engines/adaptive_weights.py`: nightly 20-session correlation of each input's overnight move with NIFTY's gap; `w = base × (0.5 + |corr|)`; names the driver of the week.
- `domain/engines/volatility.py`: India VIX 1σ/2σ bands, realised 5d vs VIX → CHEAP/FAIR/RICH, VIX percentile.
- `domain/engines/structure.py`: CPR (width NARROW/NORMAL/WIDE, against the previous CPR), floor pivots R1–R3/S1–S3, PDH/PDL/PDC, PWH/PWL.
- `domain/ladder.py`: levels within 0.1% merge into zones; strength = distinct modules; zones placed above/below/at the previous close.
- `domain/clock.session_ahead`: the session the engines prepare for.
- Application:
  - `daily.RefreshDaily` (5-year Yahoo daily bars)
  - `adaptive.UpdateAdaptiveWeights`
  - `snapshot.GetSnapshot` / `RecordSnapshot` (stored inputs only, 30 s cache)
  - `slots.SlotJobs` (shared by the loop and the manual route)
- Migration `7b2c9d4e1a6f`: `sitt_daily_bars`, `sitt_adaptive_weights`.
- Repositories: daily bars, weights, module scores (one row per date/slot/index/module).
- `GET /api/v1/sitt/snapshot?underlying=NIFTY|SENSEX`, open to any signed-in user.
- `POST /jobs/{global_sweep|night_batch}/run` is admin-only and local-only.
- The loop runs `global_sweep` (now also refreshes stale daily bars and records modules) and `night_batch` at 16:00 IST.
- Tests: 104 SITT unit tests with exact expected numbers, plus integration tests for the three repositories and the snapshot route.

**Frontend**
- Module cards: Macro Pressure (gauge, per-input contribution, regime tags, FII, driver of the week), Volatility Lab, CPR & pivots.
- Clicking a card opens a detail window: Numbers, Context, Levels, Method (formula, data time, what's pending).
- Level Ladder for the session ahead, with strength dots and the previous close.
- Readiness now shows the Phase 2 modules as ready or stale.

**Verified on real data (Fri 2026-12-04, 19:47 IST)**
- MPI +60.8 STRONG TAILWIND, hand-checked: Σ contributions 0.719 ÷ fresh weight 0.816 = 0.881; ÷ 1.45 × 100.
- Adaptive weights from 18–19 sessions: Brent corr −0.38 (driver), US5Y 0.13, US10Y 0.09, DXY 0.05, USD/INR −0.02.
- NIFTY 1σ = 243.8 pts (25,698.9 × 15.06 / 100 / √252), checked by hand. CPR NARROW (0.18%).
- Migration round trip on real rows: downgrade dropped only the two new tables (10,021 bars, 1 weights row; 303 Phase 1 readings untouched); upgrade, then the night batch refilled them.

### Phase 3: Gamma Map

**Backend**
- `domain/chain.py`: `ChainLeg`, `ChainSnap`, `ChainFacts`, `monthly_expiry`.
- `domain/engines/gamma.py`: score from PCR near ATM, OI build-up, wall position, max-pain pull (expiry day leans on max pain); regime LONG_GAMMA / AT_FLIP / SHORT_GAMMA; levels (call/put wall, flip, max pain, OI max); alerts EXPIRY_PIN and BELOW_FLIP; expiry pin read; GEX profile in the payload.
- `domain/engines/volatility.py`: straddle 1-day bands, realised vs chain ATM IV, 25-delta skew and its change since the last session, term structure (monthly - weekly ATM IV).
- `domain/clock.py`: `chain_fresh` (in session ≤ 30 min old; outside it, taken after the last close), `oi_session`.
- Application: `chains.CaptureChains` (near + monthly per index, fail-soft, feed health `options`); `GetSnapshot` reads the stored chains; `SlotJobs.options_engine` (08:45), the night batch captures closing chains, the in-session sweep refreshes the near chains.
- Infrastructure: `infrastructure/sitt/options/chain_feed.py` (`find_market_feed()`, no mock, broker errors without URLs), `analytics.py` (bridge to `options_analytics` maths), `implied.py` (Black-76 on the parity forward).
- Migration `5c1e8f3a9d27`: `sitt_chain_snaps`. Repository `SqlAlchemyChainStore`.
- The runtime enables `global_sweep`, `options_engine` and `night_batch`.
- Tests: 114 SITT context unit tests + 11 options-bridge tests (flat-vol synthetic chain must return 15% on both legs, forward from parity, OI baseline), chain-store integration test.

**Frontend**
- Gamma Map card: OI score gauge, regime and pin tags, GEX-by-strike chart (calls up, puts down, spot line, dashed flip), rows. Detail window as for the other cards.
- Volatility card shows the straddle move, skew and term. Gamma and straddle levels join the Level Ladder. Readiness marks the Gamma Map.

**Verified on real data (Fri 2026-12-04, after the close, Kite)**
- Expiries: NIFTY near Tue 8 Dec, monthly 29 Dec; SENSEX near Thu 10 Dec, monthly 31 Dec. 41 strikes per chain.
- NIFTY: implied forward 25,753 (near) and 25,840 (Dec), against the Dec future at 25,831. ATM IV 12.9 with call/put within 0.1 at each strike; 25-delta skew +0.92; term +0.89 CONTANGO; straddle 280.75 → 1-day move 198.5 (2 trading days) vs VIX 1SD 243.8. Flip 25,697.8, spot 25,698.9 → AT FLIP. Ladder zone at 25,700: CPR TC, gamma flip, PDC, put wall, max pain.
- SENSEX: flip 84,633 above spot 83,797 → SHORT GAMMA, BELOW_FLIP alert; net GEX -1,972 cr / 1%.
- Migration round trip on a restored copy of the DB with the real chain rows: downgrade dropped only `sitt_chain_snaps`; upgrade recreated it.

### Phase 4: Gap + Global Pulse + Flow + Events

**Backend**
- Domain engines:
  - `engines/global_pulse.py` (A): group moves since India's close (US cash, US futures, Asia, ADRs weighted by index weight, gold as risk-off, copper, HK tech) plus US VIX level and change, giving a -100..+100 score. Alerts: US_VIX_HIGH, ES_SELLOFF, NIKKEI_DROP.
  - `engines/gap.py` (C): GIFT fair value (premium from the futures close, else the median GIFT-minus-spot basis at recent closes), ADR-implied and MPI-implied estimates blended 60/20/20. The pre-open price overrides the blend. Gap-bucket odds come from 5 years of daily bars (filled by close, continuation). Only a quoted price (GIFT or pre-open) puts "Expected open" and the gap range on the Level Ladder.
  - `engines/flow.py` (G): FII cash band, day change in FII net index-futures contracts, futures build-up. Long ratio and net index options are ranked against a year of sessions, but only once 60 sessions are stored; an extreme raises POSITIONING_EXTREME as a contrarian flag.
  - `engines/events.py` (H): session events (an India HIGH event, or a HIGH event in session hours, makes risk HIGH), expiry, heavyweight results, the top scored headlines and their bias, the next 7 days.
  - `headline_rules.py`: the keyword scorer.
- Application:
  - `context.ContextModules` computes the four modules for `GetSnapshot`. `adr_adjusted` nets each ADR of its home stock's India day.
  - New use cases: `RefreshFlows` (plus `backfill`), `RefreshEvents` (each source at most every 6 h), `RefreshHeadlines` and `CapturePreOpen` (09:00–09:15, quotes stored as `PRE_<SYMBOL>` readings).
  - Slots: the global sweep refreshes the calendar and headlines, and flows outside the session. The night batch refreshes everything. `preopen_capture` (every 30 s, 09:00–09:08:30) is enabled.
- Infrastructure:
  - `macro/gift_series.py`: NSE IX GIFT, live only; the global-markets simulator is never used.
  - `flows/nse_flows.py`: the breadth NSE adapter with a fallback that answers nothing.
  - `flows/buildup.py`: futures-board frames classified with `futures_analytics`' rule.
  - `events/calendar_sources.py`: ForexFactory this week and next, NSE results (best effort).
  - `events/rss.py`: ET Markets, Moneycontrol, Mint; stdlib XML, 2 MB cap.
  - `events/scorers.py` and `owner_llm.py`: the owner's AI Settings LLM with a validated JSON reply, falling back to keywords.
  - `preopen_quotes.py`, `weights.py`.
- Migration `9a4f6c2e8b13`: `sitt_flows`, `sitt_events`, `sitt_headlines`.
- Setting `CN_SITT_OWNER_EMAIL`. CLI: `chartnexus-sitt events add|list|remove`, `chartnexus-sitt backfill-flows --sessions 250`.
- Readings accept a point stamped up to 2 minutes after the sweep began (GIFT is stamped with its fetch time).
- Feed health adds `nse`, `calendar` and `news`.

**Frontend**
- Cards: Global Pulse (gauge, group rows with scores), Gap Engine (gauge, estimates, bucket history, notes), Flow & Positioning (gauge, rows, contrarian tags), Event Radar (risk tag, headline bias, session events, headlines linking out; only http(s) links are followed).
- Card order: Global, Macro, Gap, Gamma, Volatility, Structure, Flow, Events. The ticker hides the ADRs and HK tech, which feed Global Pulse only. Readiness marks the four modules.

**Verified on real data (Fri 4 Dec evening and Sat 5 Dec, for Mon 7 Dec)**
- **Sources:** GIFT 25,920 (live); FII cash -456.3 cr, DII +743.2 cr (4 Dec); FII index futures 41,451 long / 130,657 short; participant OI backfilled for 234 sessions (22 Dec 2025 – 4 Dec 2026); ForexFactory 19 events; NSE results 5 events; 89 headlines from 3 feeds.
- **Gap (NIFTY):** GIFT fair value +0.24% (futures-close premium), ADR +1.23% (net of the India day), MPI -0.06%. Blend +0.38%, expected open 25,795; range -0.27% .. +1.02%. Past moderate up gaps: 345 samples, 59% filled by the close, 47% continued.
- **Global Pulse:** -30 RISK-OFF (S&P -1.95%, US VIX 20.9, gold +3.3%).
- **Flow:** +45 SUPPORTIVE (long build-up, FII futures net long up). FII long ratio at the 95th and net options at the 91st percentile over 233 sessions.
- **Event Radar:** MED (five market-moving RBI headlines, bias -1.8).
- Migration round trip on a restored copy with the real rows: downgrade dropped only the three tables; upgrade recreated them.
- **Not yet observed:** pre-open capture (needs 09:00–09:08 on a trading day); LLM headline scoring (needs `CN_SITT_OWNER_EMAIL`).

### Phase 5: Structure + Day-Type + Kite backfill

- **Kite range history:** `KiteMarketDataProvider.get_history_range(instrument, interval, start=, end=)`. `get_history(days)` now calls it, so there is one code path. Historical endpoint only; `test_kite_read_only` still passes.
- **Domain** `domain/intraday.py`:
  - `MinuteBar`, `DayRecord`.
  - `tpo_profile`: time at price, because index candles have no volume. Each minute is spread over the buckets it covers (NIFTY 5 points, SENSEX 20). POC is the busiest bucket; a 70% value area grows from the POC.
  - `label_day`:
    - TRAP: the first break of the first hour's range one way, then a close beyond the other side;
    - TREND: close in the outer 20% and range > 1 sigma (VIX × close / √252);
    - RANGE: range < 1 sigma and close in the middle 60%;
    - otherwise OTHER.
  - `first_break`, `shape_of` (P / b / D / TREND), `gap_fills` (by 10:30, by the close), `naked_pocs` (last 10 sessions; the last session's POC is never "naked").
  - `build_record`.
  - Config: `ProfileConfig` and `DayTypeConfig`. The latter holds the VIX buckets 13 / 18, `min_matches` 30, `knn` 30, and an approximate expiry weekday schedule by date.
- **Engine** `engines/daytype.py`:
  - Features known before the open: gap bucket and direction, VIX bucket, CPR width, previous shape, expiry.
  - Match exactly first. Then relax in the order expiry, shape, CPR, VIX (the gap is never dropped). Then k-NN on standardised gap %, VIX and CPR width.
  - Output: P(trend / range / trap / other), P(gap filled by 10:30), P(up close), median range, n, method and the last 10 matched dates.
- **Structure** adds POC / VAH / VAL and the naked POCs to the ladder, plus the previous day's label and shape. **Gap** odds gain `filled_by_1030` / `samples_1030` from the records.
- **Use cases** `application/bars.py`:
  - `BackfillBars` fills forward first (from the newest bar to now), then walks back in 60-day spans to 5 years. No progress table: the stored bars are the progress. It stops walking back at the first empty span (Kite has nothing older), and history within 7 days of the target counts as complete.
  - `RebuildDays` reads the bars a month at a time. It chains records (previous close, CPR, shape), falls back to the daily series for the first day, and reads the VIX close from the daily bars.
  - Night batch: forward fill plus records for the last 10 days. Health source `history`.
- **Persistence:** `SqlAlchemyBarStore` (into the Phase 1 `sitt_bars_1m`, insert-or-ignore, IST session days) and `SqlAlchemyDayRecordStore` (upsert by underlying + day). Adapter `infrastructure/sitt/history.py` (Kite only; FYERS or mock is "unavailable").
- **CLI:** `chartnexus-sitt backfill-bars [--underlying NIFTY SENSEX] [--years 5] [--max-requests N] [--no-rebuild]`, `chartnexus-sitt rebuild-days`.
- **Frontend:**
  - "Structure & profile" card;
  - new "Day-Type Predictor" card with a trend / range / trap / other split bar (`dayTypeSplit`, largest-remainder percentages);
  - Gap card shows the 10:30 fill;
  - Readiness gains "Market profile (TPO)" and "Day-Type Predictor".
- **Bugs found by the tests and fixed before the report:**
  - TRAP could never fire with a "broke one side only" rule (closing below the IB low means trading below it), so it now uses the side broken first.
  - A re-run of the backfill would have re-asked Kite for the few days between the target and the first session, every time.
- **Verified:**
  - backend ruff, format, mypy (766 files), lint-imports and `alembic check` clean;
  - unit and architecture: 2,385 passed;
  - SITT integration: 15 passed;
  - frontend lint and typecheck clean; 1,471 tests passed.
  - Round trip on a copy restored from `backups/pre-sitt-phase5-20261205.dump`: upgrade, then a row, then downgrade (only `sitt_day_records` dropped, 234 flow rows kept), then upgrade.
  - Live snapshot: all 9 modules in order; Day-Type and the profile fail soft without bars.

### Phase 6: Master Bias

Owner decisions (2026-12-05): no AI, no alerts and no per-user data in SITT.

- **Master Bias** `engines/bias.py`:
  - SPEC §5.J weights: normal gamma 25 / gap 20 / macro 20 / structure 15 / flow 10 / global 10; on expiry gamma 35, gap 15, macro 15. Stale modules are dropped and the rest renormalised.
  - Structure has no score of its own, so it leans by the expected open (previous close × gap): ±50 against the CPR and ±50 against the previous value area.
  - Confidence 1–10: start at 10; −2 when more than two modules disagree; −2 when event risk is HIGH; −1 per stale module; −1 when the day-type sample is under 50.
  - The `bias` module comes first in the snapshot, so it is recorded with the other modules (`sitt_module_scores`).
- **Headlines** are scored by keywords only (`events/scorers.py`).
- **Frontend:** Master Bias card (gauge and each module's weighted part).
- **Removed (owner, 2026-12-05), never committed:** AI brief (v1/final, validator, diff), Ask Cortex, the brief and login-alert slots, SITT Telegram alerts, LLM headline scoring, `CN_SITT_OWNER_EMAIL`, Lock Plan, and the Phase 6 migration that held their tables. The dev DB was stepped back to `3d7b1e5f2c84` (backup `backups/pre-sitt-remove-ai-20261205.dump`).

## Dropped by the owner (2026-12-05)

- **Phase 7: Live Confirmation** (opening type, scenario tracker, live gamma refresh) and **Phase 8: Journal + Review** (grading, scorecards, reweighting, 15:45 summary, calibration). Not built and not planned. The Live and Review mode buttons stay as views of the same modules.

## Owner actions (status on 2026-12-05)

- Phases 0–6 are committed (`bca086e`) and pushed to `origin` and `backup`.
- Production: add a `chartnexus-sitt` service (`compose.prod.yml`, `x-backend-env`) before SITT is used outside local; until then the deployed page stays empty.
- Restart the dev API (its `--reload` may still serve removed routes).
- Reconnect Kite, then run `uv run chartnexus-sitt backfill-bars` (about 62 requests; safe to stop and re-run).

## Known issues / open questions

- **Phase 6:**
  - **Weekend gap dominates the bias:** with no GIFT data, the ADR-only gap scored +100 and gave about half of the bias on 5 Dec. There is no calibration step now that Phase 8 is dropped.
  - The bias weights and bands are uncalibrated starting values (no journal to grade them).
- **Phase 5:**
  - **Not run on real history yet** (Kite expired). The profile, labels and odds are unit-tested on synthetic sessions only.
  - **Expiry flag** comes from a weekday schedule by date (NIFTY Thu → Tue from Sep 2025; SENSEX Fri → Tue Jan 2025 → Thu Sep 2025). A holiday that moved an expiry is missed. On the live day, the gamma chain's real expiry is used.
  - **Not matched on:** gamma regime, MPI, Global Risk and event risk. They have no history before SITT.
  - **SENSEX bucket** of 20 points is a starting value. Labels and thresholds (20% / 60%, VIX 13 / 18) are uncalibrated.
  - Bars from 09:15 to 15:29 only (Kite's session). The first record of the backfill uses the daily series for its previous close and CPR.
- **Phase 4:**
  - **Pre-open:** whether Kite shows a discovered pre-open price before 09:08 is unverified. Until it does, a quote equal to the previous close is skipped and the gap falls back to the blend.
  - **Headlines are keyword-scored only** (no AI in SITT). The scorer is blunt: it tags RBI headlines impact 3 whatever their tone.
  - **GIFT chip** shows "—" for change: its single live point has no India-close base.
  - **Calendar coverage:** ForexFactory publishes next week's file late in the week, so on a Friday or weekend "upcoming" may be thin. NSE's event API often refuses non-browser clients (calendar health still reads ok while ForexFactory answers). India macro events (RBI, CPI, GDP) are owner-maintained via the CLI.
  - **Weights:** SENSEX heavyweights and pre-open use the catalog's NIFTY 50 weights (approximate). ADR netting ignores the USD/INR move.
  - **Cash flows:** NSE's cash API gives only recent sessions (4 stored), so the 5-day sums run on what is held. Participant OI has 234 sessions.
  - **Calibration:** global bands, gap blend weights, MPI-to-gap scale and flow bands are uncalibrated starting values.
- **Two HUGIN integration tests** (`test_hugin_memory_repo.py`) fail on a non-trading day. Their fixture's trading day and `_ist_today()` disagree on a Saturday. The files are unchanged since October, so this is not caused by SITT.

- **Decided 2026-12-05:** no AI, no alerts and no per-user data in SITT.
- **NSE holidays:** `SittConfig.holidays` is empty, so a holiday is treated as a trading day (AGENTS.md open item 4).
- **Yahoo coverage outside Indian hours:**
  - `INR=X` stopped updating at about 15:31 IST on 2026-12-04, and `^INDIAVIX` is a session-hours series. Both show STALE out of hours, which is the truth. The spec's primary source for USD/INR is Kite CDS futures (from 09:00), still to do.
  - `2YY=F` returned a print from 30 Nov, so US 2Y falls back to FRED (end of day, marked delayed).
- Live (market-hours) behaviour of the sweep has not been observed yet. Every Phase 1–2 check ran on Friday evening (REVIEW mode), so the LIVE path, an intraday USD/INR reading and the rupee regime still need a market session.
- **OI change is "unavailable" until two sessions are captured.** The first baseline is tonight's closing chain; Monday's chains get real OI changes. Kite's own OI change is 0 when its pre-open baseline is missing.
- **The shared IV backfill (`market_data/domain/implied_volatility.py`) solves on spot at 7%.** That gives a false call-over-put skew that also reaches Options Lab. SITT doesn't use it. Fixing it app-wide is a separate decision for the owner.
- Kite returns about ±20 strikes per chain, so the far wings (and some 25-delta strikes on monthly SENSEX) are thin. Monthly SENSEX IVs are noisy (illiquid).
- Gamma weights, PCR bands and the max-pain unit are uncalibrated starting values.
- Phase 3 needs a market session to verify against Kite's terminal: in-session refresh, live OI change, expiry-day pin read (NIFTY Tue 8 Dec, SENSEX Thu 10 Dec).
- Rows for `trade_date = 2026-12-04` in `sitt_module_scores` came from a run before the `session_ahead` fix, so their levels are built on the 3 Dec bar. Harmless, but they can be deleted on request.
- Thresholds (bands, danger zones, CPR widths, full scale, CHEAP/RICH ratios) are uncalibrated starting values until the Phase 5 backfill.
