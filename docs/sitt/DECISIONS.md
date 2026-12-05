# SITT — decision log (append-only)

One line per decision: what, and why. The full reasoning is in [ADR 0003](../adr/0003-sitt-terminal.md).

| Date | Decision | Why |
|---|---|---|
| 2026-12-04 | Name: SITT, "Super Intelligence Trade Terminal", route `/sitt`, in the Dashboards menu | Owner's choice |
| 2026-12-04 | Bounded context `contexts/sitt` + `infrastructure/sitt/build_sitt.py` bridge | Enforced import contracts |
| 2026-12-04 | ~~Single-user: admin-only~~ superseded below | First reading of "single user" |
| 2026-12-04 | Discipline Guard, trade log, trades-vs-plan dropped; no order/position reads | Owner's choice; keeps broker access read-only |
| 2026-12-04 | Runtime loop + IST slot table instead of APScheduler | Same pattern as every other loop |
| 2026-12-04 | Plain Postgres, no TimescaleDB | About 1M rows; no new extension |
| 2026-12-04 | Realtime: new `sitt:{UNDERLYING}` topic in the existing process | One websocket, existing contract |
| 2026-12-04 | LLM = owner's AI Settings key; Telegram = owner's Trade Buddy channel | No new secrets |
| 2026-12-04 | 5-year 1-minute history backfilled from Kite historical | Owner's choice |
| 2026-12-04 | Thresholds in `domain/config.py`; weights versioned in DB, used only after approval | Pure, testable, calibratable |
| 2026-12-04 | Mock-fed modules are shown MOCK/STALE and are excluded from the Master Bias | "Fail soft, never lie" |
| 2026-12-04 | Global sweep runs every 15 min from 06:30 to 15:30, not only until 09:15 | Keeps the ticker and intraday shock checks current through the session |
| 2026-12-04 | Macro change measured from the last 15:30 IST close; z-score from the same elapsed window over 20 sessions (Yahoo 15m bars, 1 month) | Only post-close moves reach tomorrow's open |
| 2026-12-04 | A stale primary reading does not end the search; the fallback is tried and the newer reading kept | Yahoo `2YY=F` went quiet for days; FRED had a newer print |
| 2026-12-04 | FRED readings are always marked delayed and carry no z-score | End-of-day only; must never feed a live score |
| 2026-12-04 | Staleness is decided when the page is read, not when the reading was stored | A reading fresh at 08:45 is stale at 10:30 if nothing replaced it |
| 2026-12-04 | Realtime topic and `CN_SITT_OWNER_EMAIL` deferred to the phases that use them | Nothing to send or read yet; avoids dead config and contract churn |
| 2026-12-04 | Holidays empty until a verified NSE list is loaded | Must not be guessed |
| 2026-12-04 | Single-user *design* (one shared view, no user columns), **open to every signed-in user**; only the local manual-job route is admin-only | Owner clarified: "all users can use this feature" |
| 2026-12-04 | Straddle-implied move, 25-delta skew and term structure moved from Phase 2 to Phase 3 | They need option chains; Phase 3 fetches one per slot for the Gamma Map, so one fetch serves both |
| 2026-12-04 | Phase 2 Volatility uses India VIX as the implied input (realised 5d / VIX → CHEAP/FAIR/RICH) | Honest stand-in until the straddle arrives |
| 2026-12-04 | Page reads compute modules from stored inputs only (no outside calls), cached 30 s per index; slot jobs store a copy per slot | Many viewers never spend a provider's quota; staleness is decided at read time |
| 2026-12-04 | Forward-looking engines target `session_ahead`: today until 15:30, then the next trading day | After Friday's close the levels are Monday's, from Friday's bar |
| 2026-12-04 | Daily bars from Yahoo (5y) for the 5 scored inputs, India VIX, NIFTY, SENSEX; refreshed nightly and whenever older than 6 h | Trend, danger zones, OHLC levels and RV without a broker call; the Kite backfill (Phase 5) adds 1-minute bars |
| 2026-12-04 | Adaptive weights from Yahoo 15-minute bars (overnight move 15:30 → 09:15) vs NIFTY's gap; inputs with < 10 samples keep base weight | Works today, before the Phase 5 backfill; never guesses a weight |
| 2026-12-04 | MPI scores the five weighted inputs only; the spec's 15% "context" (2Y, USD/JPY, gold, copper, S&P) drives regimes and alerts | Matches the spec's "regime checks / alerts" note; weights renormalised to 1 |
| 2026-12-04 | MPI full scale 1.45 (a full -2 change with a bearish trend) maps to ±100, clamped | Danger only subtracts; a starting value to calibrate |
| 2026-12-04 | Curve uses 5s10s when the 2Y is not fresh | The 2Y is often only an end-of-day FRED print |
| 2026-12-04 | Danger zones: Brent > $90; USD/INR within 0.3% of its 5-year high; US10Y/5Y/DXY at or above their 60-session closing high | Spec's examples, made concrete; to calibrate |
| 2026-12-04 | India 10Y and Japan 10Y alerts not built | No free intraday source; listed as unavailable in the module |
| 2026-12-04 | Phase 3: chains come from `find_market_feed()` with **no mock fallback**; a simulated chain is refused and Gamma shows STALE | OI that was made up must never be scored |
| 2026-12-04 | Gamma maths (GEX, flip, walls, max pain, PCR, greeks) reused from `options_analytics` through the `infrastructure/sitt/options/analytics.py` bridge; the domain sees plain `ChainFacts` | Contexts never import each other; one formula for the whole app |
| 2026-12-04 | GEX units follow `gex_math`: OI in underlying units (no lot multiplier), crore per 1% move; dealers long calls, short puts | Same numbers as Options Lab; the dealer assumption is an approximation in India |
| 2026-12-04 | SITT solves its own IVs with Black-76 on the put-call-parity forward, valued at the 15:30 close when captured after hours | The shared spot-based backfill put NIFTY call IVs ~3.4 pts above put IVs at the same strike (a false negative skew). On the forward they agree within ~0.1; the implied NIFTY Dec forward (25,840) matched the Dec future (25,831) |
| 2026-12-04 | OI change is computed against SITT's own stored chain of the same expiry from the previous session; Kite's all-zero change is treated as "unavailable", never as "no change" | Kite publishes no previous OI; without a pre-open baseline its adapter reports 0 |
| 2026-12-04 | Gamma score = PCR near ATM (30%) + OI build-up (25%) + wall position (25%) + max-pain pull (20%); expiry day 20/20/20/40; missing components renormalised | The Master Bias needs a directional Gamma/OI number (25%, 35% on expiry) |
| 2026-12-04 | Regime: LONG_GAMMA above the flip with positive net GEX, AT_FLIP within 0.1% of it, else SHORT_GAMMA | NIFTY closed 1 point from its flip; a hard line would flip-flop on noise |
| 2026-12-04 | Chains stored compactly (`sitt_chain_snaps`, legs as JSON arrays): near + monthly at 08:45 and 16:00, near only on each in-session sweep | Enough for the skew change, term structure and OI baseline without a per-leg table |
| 2026-12-04 | Straddle 1-day move = (ATM CE + PE) / sqrt(trading days to expiry); realised-vs-implied uses the chain's ATM IV when a fresh chain exists, else India VIX | Spec D; VIX stays the fallback |
| 2026-12-05 | Phase 4: GIFT Nifty from NSE IX through the global-markets adapter with a fallback that answers nothing (its own fallback is a simulator) | A simulated GIFT must never move the gap estimate |
| 2026-12-05 | GIFT premium = near future's close - spot close, taken from SITT's closing chain capture; else the median GIFT-minus-spot at recent closes from SITT's own GIFT readings | GIFT trades at a carry premium; comparing it straight to spot overstates the gap |
| 2026-12-05 | SENSEX has no GIFT contract: its gap applies NIFTY's GIFT % ("via NIFTY") | Closest liquid proxy |
| 2026-12-05 | ADR moves are netted of their home stock's India session (HDFCBANK.NS etc. daily bars); an ADR without that bar is dropped; FX ignored | Measured from the last US close, an ADR's move already holds the India day that is in the index close: live data showed +2.26% raw vs +1.53% net |
| 2026-12-05 | ADR proxy = index-weighted mean of the four ADR moves, not a contribution sum | Four ADRs cover ~28% of NIFTY; a contribution would understate the move |
| 2026-12-05 | Global Pulse measures every market since India's 15:30 close; Asia therefore reads 0 in the evening and informs only the morning | One consistent window with the MPI |
| 2026-12-05 | HK tech via 3033.HK (Yahoo ^HSTECH returns 404) | Tracks the Hang Seng TECH index |
| 2026-12-05 | Gap blend weights GIFT 60 / ADR 20 / MPI 20, missing ones renormalised; confidence x0.6 without GIFT; pre-open price overrides the blend | Spec C; GIFT is the only quoted estimate |
| 2026-12-05 | Only a quoted price (GIFT or pre-open) puts the expected open and gap range on the Level Ladder | An ADR-only weekend estimate (+1.59% at 12% confidence) drew false levels |
| 2026-12-05 | Gap-bucket odds (filled by close, continuation) from 5 years of daily bars; filled-by-10:30 deferred to Phase 5 (needs 1-minute bars); predicted-vs-actual comparison deferred to Phase 8 | Data available now |
| 2026-12-05 | Flow: FII cash 40 / index-futures net change 30 / build-up 30; percentiles need 60 stored sessions; `backfill-flows` reads past participant-OI files 1 s apart | A rank among two days said "100th percentile" on first run |
| 2026-12-05 | Flow label is a tone (SUPPORTIVE / MIXED / HOSTILE) plus the FII cash figure | "INFLOWS - FII selling" contradicted itself |
| 2026-12-05 | Futures build-up from the stored futures-board frames (last frame of the last two sessions, same contract), classified by futures_analytics' rule | Future Lab and SITT never disagree; no extra broker calls |
| 2026-12-05 | Headlines scored by the owner's AI Settings LLM (`CN_SITT_OWNER_EMAIL`), reply validated against a schema, keywords for anything skipped or on failure; titles treated as untrusted data | Owner decision: the LLM is the AI Settings key |
| 2026-12-05 | Calendar: ForexFactory weekly JSON (polled at most every 6 h), NSE results best effort, India macro events by CLI; Business Standard RSS dropped (403) | No free, reliable India macro calendar |
| 2026-12-05 | Heavyweights for pre-open and results come from the catalog's NIFTY 50 weight table, also used for SENSEX | Only table available; ordering holds, percentages are approximate |
| 2026-12-05 | Market profile is time at price (TPO), each minute spread over the buckets its range covers; NIFTY 5-point and SENSEX 20-point buckets | Kite index candles have no volume |
| 2026-12-05 | TRAP uses the side of the first hour's range broken first, then a close beyond the other side | "Broke one side only" can never close beyond the other side |
| 2026-12-05 | The 1-minute backfill keeps no progress table: forward from the newest bar, back from the oldest in 60-day spans, stop at the first empty span or within 7 days of the 5-year target | Stored bars are the progress; re-runs cost nothing once complete |
| 2026-12-05 | Backfill is Kite only (date-range historical); FYERS or mock is reported as unavailable | Mixing sources would distort five years of profiles |
| 2026-12-05 | Expiry flag from an approximate weekday schedule by date; the live day uses the chain's real expiry | No stored history of expiry dates |
| 2026-12-05 | Day-Type matches only on features with history (gap, VIX, CPR, previous shape, expiry); gamma, MPI, global and events are left out until the journal holds them | Matching on unknowns would be guesswork |
| 2026-12-05 | Relax order expiry > shape > CPR > VIX, never the gap; then k-NN (k = 30) on standardised gap %, VIX, CPR width | Keeps the strongest feature (gap) to the end |
| 2026-12-05 | No Telegram alerts in SITT (spec §L): live scenario and level changes are shown on the page only | Owner decision: "I don't need this module" |
| 2026-12-05 | Lock Plan and Ask Cortex chat are per user (user column on `sitt_plans` and `sitt_chat_messages`); chat runs on each user's own AI Settings key. Everything computed (modules, Master Bias, brief, scenarios) stays shared | Owner decision: "per user"; a shared chat would expose one user's questions to others |
| 2026-12-05 | **Telegram alerts restored** (reverses the row above): per user, opt-in on the SITT page, sent through each user's own Trade Buddy Telegram connection; deduplicated and rate-limited per user | Owner decision: "implement Telegram alerts too" |
| 2026-12-05 | Structure enters the Master Bias as a lean: expected open vs CPR (±50) and vs the previous value area (±50) | The spec weights Structure 15% but the module has no direction of its own |
| 2026-12-05 | **No AI and no alerts in SITT** (owner): the AI brief, Ask Cortex, LLM headline scoring, `CN_SITT_OWNER_EMAIL` and SITT Telegram alerts were removed before commit | The owner does not want them on this page. Telegram and AI stay in the rest of ChartNexus |
| 2026-12-05 | **Lock Plan removed** (owner): SITT keeps no per-user data; Phase 6 adds no table (head stays `3d7b1e5f2c84`) | The owner does not need it |
| 2026-12-05 | **Phases 7 and 8 dropped** (owner): no live confirmation, scenario tracker, journal or calibration | Not needed; SITT ends at Phase 6 |
| 2026-12-05 | Page restyled to the owner's mockup (framed header, big Master Bias bar, light ticker strip) without the mockup's AI brief, scenarios, Lock Plan or Discipline Guard | Those were removed by the owner |
| 2026-12-05 | Freshness respects closed markets: while India is shut, a print stamped after India's last close stays current; in session the per-indicator window applies | Friday night's prints went stale over the weekend, and US-hours yields and US VIX were stale every pre-market. Cost: a feed frozen after the close looks closed until 09:15 |
| 2026-12-05 | Move and score cells are green when they help Indian equities and red when they hurt; regime tags are tinted | Owner request |
