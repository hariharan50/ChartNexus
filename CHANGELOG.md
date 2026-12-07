# Changelog

Notable changes to ChartNexus. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project is
pre-release and does not yet version its API.

Releases 1.2.0 through 1.5.0 were tagged without changelog entries; their
changes are not recorded here.

## [Unreleased]

## [2.4.0] — 2026-12-07

Smarter AI agents: Hella reads OI flow and volatility, STRYX scans, scores and grades
its own calls.

### Added

- **Hella reads the recent OI flow.** New `get_oi_change` tool: which strikes saw call or
  put writing and unwinding over the last 15, 30 or 60 minutes, with the future's move.
- **Hella reads volatility.** New `get_volatility` tool: India VIX and its day change, ATM
  IV against recent sessions, put-call skew, premiums for the strikes near ATM, the
  straddle's expected move, and whether premiums are cheap or expensive.
- **Sharper trade card.** Hella can say NO TRADE, and the card shows confidence, the
  contract's premium entry, stop and target, a cancel condition and the data time.
- **Direct signals switch** (`CN_LLM_AGENT_DIRECT_SIGNALS`, off by default): plain BUY/SELL
  calls without the educational framing, for the owner testing their own agents.
- **STRYX scans before it calls.** Two new tools: a one-call market snapshot (spot, futures,
  chain, max pain/PCR, gamma, 30-minute OI flow, VIX/IV) and a setup scan that computes
  5m/15m/1h structure (BOS/CHoCH, liquidity sweeps, ADX, range expansion), checks each
  entry style's trigger, and scores both directions out of 10.
- **STRYX's gate is enforced in code.** A LIVE call needs a scan this turn, a score of at
  least 7/10 in its direction (8 for a style with a weak record), and the trading window
  (09:30 to 15:00 IST; no option buying after 14:30 on expiry day). Otherwise it is
  downgraded to WATCHING and does not use the daily LIVE budget.
- **STRYX grades its own calls.** LIVE calls store their underlying levels; the journal
  grades them against 1-minute bars (target 2, target 1, stop, not triggered, or closed
  flat) and feeds the 30-day win rate per entry style back into STRYX. The STRYX page shows
  today's results and the 30-day record. The call card shows direction, score and premium
  entry, stop and target.

### Fixed

- **The AI Console says what went wrong.** "Could not reach Hella" is replaced by the real
  reason: the server is offline, you were signed out, your Kite session expired, the broker
  isn't responding, or the answer took too long.
- **Hella no longer sees a simulated spot next to live data.** If a spot quote comes back
  simulated (a broker blip just after a restart), her tool retries once, then uses the live
  option chain's spot.

### Upgrading

- Run `alembic upgrade head` (head `e7a2c4f8b1d3`). The migration adds nullable columns to
  `stryx_calls` only; it is safe while the previous release runs.

## [2.3.0] — 2026-12-07

Gamma Exposure now reads what kind of day the options book is set up for, Historical
mode replays past sessions correctly, a chat-app AI Console, live data for NIFTYFPI
and FOCIT, and SITT removed. No migration in production.

### Added

- **Gamma Exposure behaviour read** (`/options/gamma-exposure`): a regime card
  (positive, negative or mixed gamma, with a 0.1% band around the flip), key levels
  with the pin strike and max pain, a gamma curve repriced across spot, a regime
  timeline with flip crossings, expiry-day and confluence panels, an "India writers"
  view and a "How to read" guide. Educational only: it describes conditions, never a
  buy or sell call.
- **AI Console chat layout** for Hella and STRYX: a sidebar of chats grouped by day
  (kept 7 days in the browser), search, Copy, Ask again and Stop. Hella's trade ideas
  come back as a trade card (bias, entry, stop, targets, risk:reward) and STRYX calls
  as call cards.
- **Save-then-confirm for Power AI Agents** (Settings): switches change a draft until
  Save, and turning HUGIN on asks you to type CONFIRM first, because it spends LLM
  tokens every hour.
- A **"Simulated" warning** under the instrument picker whenever an instrument's
  prices come from the simulator, not the market.

### Fixed

- **Historical mode** on every Options Lab page replays a past day on the expiry that
  day archived. Before, it said "No session archived" once that contract expired.
- **NIFTYFPI and FOCIT** use live Kite option chains (monthly expiries). Before, their
  spot names were missing and they ran on simulated data all day under a "live" dot.
- **The AI agents never answer on simulated prices.** Hella, STRYX, HUGIN and MME100
  need your own live broker connection and otherwise ask you to connect it, without
  spending LLM tokens.
- MultiStrike charts no longer repeat axis labels when the future barely moves, and
  the Open Interest chart's Spot label no longer covers a strike.

### Removed

- **SITT (Super Intelligence Trade Terminal, `/sitt`)**: its page, API, background
  loop, `chartnexus-sitt` CLI and `sitt_*` tables. It was added after 2.2.0 and never
  released.

### Upgrading

- No migration: production never ran the SITT migrations. The `CN_SITT_*` settings
  are no longer read and can be removed from `.env` files.
- The Gamma Exposure payload cache key moved to `lab:gex:v2`; old entries expire on
  their own (12 s).

## [2.2.0] — 2026-12-03

Red-orange brand colour across the app, a Red Orange light theme, a
rewritten marketing site, the API latency monitor and server-only admins.
No migration. Two optional settings (see Upgrading).

### Added

- **Red Orange layout** (Settings → Customization → Layout, light group):
  Classic Blue with the blue accent replaced by the brand red-orange
  `#FF4D00`. Applied before first paint like the other layouts.
- **Marketing site**: a "Four desks" section on Home (Options Lab, Future
  Lab, Trade Buddy, AI Console, each linking to its group on Features) and a
  "Bring your own broker" section (Zerodha Kite and FYERS, encrypted keys,
  read-only). Features is grouped by desk; How it works gains a Trade Buddy
  step; the FAQ covers alerts, AI, the daily Kite login and key safety.
- **API Latency Monitor** (Admin → API Monitor, `/admin/api-monitor`). Every
  outbound call (Kite, FYERS, NSE, Yahoo, NSE IX, Telegram, WhatsApp, Google)
  is timed at the shared HTTP client and shown by provider, endpoint and
  caller (background job or page), with error rates, approximate p50/p95/p99,
  a traffic chart, today's broker quota and the last 500 calls. Ranges: 1h,
  6h, 24h, 7d. Also: provider health cards (healthy / degraded / failing /
  idle over the last 15 min; rejected 4xx requests don't count as failing),
  change against the previous period, calls per minute now and the busiest
  minute, a latency distribution, an error breakdown with the latest
  failures, per-broker-connection usage, filters by provider and caller,
  click-through endpoint detail, endpoint search and CSV export, and
  errors-only / slow-only views of recent calls. Stored in Redis only (minute buckets kept 25 h, hourly 8 d); no
  migration. Query strings, headers and credentials are never recorded.
- **My broker usage** card in Settings → Broker Integration: each user's own
  calls, errors, latency and quota, filtered server-side to their own app.
- **Platform admins.** `chartnexus-admin list | grant | revoke | audit` is the
  only way to make or remove an admin; there is no web route for it. At most
  `CN_AUTH_ADMIN_MAX_COUNT` admins (default 3), only active accounts, never
  the last admin; every change signs the account out and is audited. Admin
  endpoints re-check the role in the database on every request.

### Upgrading

- Optional settings: `CN_OTEL_API_MONITOR_ENABLED` (default `true`) and
  `CN_AUTH_ADMIN_MAX_COUNT` (default `3`).
- After deploying, grant the first admin on the server:
  `uv run chartnexus-admin grant --email <you>`.

### Changed

- **Brand colour is red-orange `#FF4D00`** everywhere orange was used: primary
  buttons, the logo, Quick Reset, spinners and focus rings, the marketing
  site, and the accents of Classic Dark, Midnight and Warm Cream (the last
  uses the deeper `#B83700` for text). Filled buttons now carry dark text
  (white on this orange is 3.3:1). Blue accents in Classic Blue and Dark
  Mode are unchanged.
- **Sign in / Create account**: the side panel is charcoal with a red-orange
  glow and accents; under the landing's light theme the form side is white.
- **Marketing site typography**: Source Serif 4 headings (self-hosted, OFL)
  with Inter body text, a 60/50/40/36 px heading scale, 15 px body, and 90% /
  60% ink levels. The light theme is white instead of sand.
- **Marketing site copy** now matches the product: Kite and FYERS instead of
  "Fyers" only, 200+ F&O instruments instead of three indices, correct lot
  sizes (NIFTY 65, BANKNIFTY 30), Future Lab, volatility tools, FII/DII,
  Trade Buddy and the AI Console described; the "coming soon" list holds only
  tools still unbuilt. AI is described as explaining, never recommending —
  trade-call agents are not advertised. Dead social icons and the language
  selector were removed from the footer.
- **Market Analysis (AI Console)** redesigned:
  - all three horizons at once, each with its call, confidence and a meter;
  - a signal-consensus card;
  - a p(up) gauge with the HOLD band shaded, explaining why a call is HOLD;
  - signed driver bars with a plain-English hint for each driver;
  - data coverage shown next to confidence;
  - a sorted levels ladder with distance from spot and the nearest level marked;
  - an explained empty trade scaffold, with risk and reward in points;
  - a call-change timeline;
  - "updated N s ago" and a refresh button;
  - "Ask Hella" questions that open the agent with the question typed in;
  - the real data source in the footer (it used to say "Data by NSE").
- Guidance responses carry signed driver impacts (`factors`), the HOLD
  `band` per horizon, and `coverage`. These are additive with defaults, so
  cached payloads still load.

### Fixed

- AI agents (Hella, STRYX, MME100, HUGIN): the gamma-exposure tool always
  answered "gamma flip n/a". It read a top-level field that the time-series
  GEX payload never has. It now reports the latest frame's flip, net GEX with
  long/short-gamma regime, and the call and put walls.
- Put-Call Ratio and Smart OI: the OI change charts no longer sit flat at 0
  under Kite before a previous-OI baseline exists; changes are measured from
  the session's first capture.
- Controls filled with the accent colour (avatars, index tabs, active nav
  icon, the Layout "Active" badge, save buttons and others) use text that
  suits each theme instead of a fixed white.
- Marketing site light theme: status chips and the chain widget's market
  colours now clear WCAG AA contrast.

## [2.1.0] — 2026-11-19

Kite OI change fixes and visual polish. No migration or configuration change.

### Added

- The Tools grid shows a drawn line icon for each tool (Option Greeks,
  Straddle Chart, Straddle PnL Simulator, Trade Buddy) instead of two-letter
  monograms.
- Broker integration settings show the Kite and FYERS logos instead of a
  single letter.

### Fixed

- Kite: reconnecting before 09:15 now captures the previous-OI baseline, so
  OI change is no longer zero all day when the 08:35 morning sync found the
  token expired.
- Open Interest page: OI change no longer reads +0 all day under Kite without
  a baseline; the earliest captured frame is used as the session open.

## [2.0.0] — 2026-11-19

A major release: a second broker, Trade Buddy rebuilt for many users, and the
first version number the app itself reports (it said 0.1.0 until now).

### Upgrading

- Run `alembic upgrade head` (head `d3e8a1f5c9b2`). The Trade Buddy migration
  moves state and alert channels into Postgres and encrypts them in place, so
  `CN_SECURITY_ENCRYPTION_KEY` must be set before it runs. Back up first.
- Trade Buddy no longer reads alert credentials from the environment: the
  `CN_TRADE_BUDDY_TELEGRAM_*` and `…_WHATSAPP_*` variables are ignored. Each
  user connects their own Telegram bot and WhatsApp in the app. Existing
  single-operator JSON state can be copied into one account with
  `uv run chartnexus-trade-buddy import-legacy --email <user>`.
- Production needs `CN_KITE_REDIRECT_URI` set, or the API will not start.

### Added

- **Zerodha Kite Connect** as a second market-data broker beside FYERS
  (read-only; no order, portfolio, margin or GTT path). A user may save keys
  for both; one connection is active at a time.
- **Per-user Trade Buddy.** Every user marks their own levels and receives
  alerts on their own Telegram bot and WhatsApp (CallMeBot). State is one
  Postgres row per user and index; channel secrets and targets are AES-256-GCM
  encrypted and only ever shown masked to their last four characters.
- One shared market feed serves every user's watcher: each tick fans out to
  every user's engine for that index, with batched state writes and one ATR
  call per index per day.
- Telegram alerts are spaced cards: a headline per kind (approaching, touched,
  breakout/breakdown, wick rejected, reclaimed, gapped through), level, price
  and move in an aligned block, a one-line meaning, and the time in IST.
- WhatsApp card in the Trade Buddy Delivery panel; Quick Reset for levels.
- `import-legacy` command for moving old single-operator Trade Buddy state.
- A single motion scale for the web app (six durations, three easings) and a
  `<Skeleton>` loading placeholder.

### Changed

- About fifty component animations that never ran now do: CSS Modules had
  renamed the shared keyframes they referenced. `check-css-modules` now fails
  on the pattern.
- Market-wide jobs pick the feed from any tenant's active, unexpired Kite
  connection, then FYERS, then mock.

### Fixed

- Sign-in no longer shows raw backend exception text (hosts, ports, errno);
  an unhandled error reads "Something went wrong on our side" with a request
  reference. When the API is down, pages say the server cannot be reached
  instead of a bare 500/502.
- Every user- or feed-supplied string in a Telegram alert is HTML-escaped; a
  stray `<` or `&` used to make Telegram reject the alert.
- An expired Kite connection is skipped when choosing the market feed.
- The futures OI sweep runs only during market hours.
- The first live capture of a session purges that day's mock frames, so the
  option-chain archive never mixes real and simulated data.
- Production deploy passes Trade Buddy's settings through to the containers.
- Alert errors never carry a token, chat id or phone number.

### Docs

- Every document in `docs/` brought up to date; `AGENTS.md` and `CLAUDE.md`
  added as the guide for coding agents.

## [1.10.0] — 2026-11-11

The changelog entry for this release was written after it was tagged.

### Added

**Trade Buddy**

- A level-alert watcher, under Tools. Six levels marked per index before the
  open (S1-S3, R1-R3); through the session a Fyers WebSocket feeds each tick
  into a per-level state machine that reports approaches, touches, confirmed
  breaks, rejected wicks, reclaims and opening gaps. NIFTY, BANKNIFTY and
  SENSEX, each watched independently.
- A break is a *held* move, not a crossing: price must pass a buffer beyond the
  level and stay past it continuously for the confirmation window. The hold
  timer resets on re-entry rather than accumulating, so twenty one-second pokes
  never add up to a twenty-second hold — and the rejected wick is reported, so
  the absence of a break alert is evidence rather than silence.
- Once broken, a level stays broken until price crosses the buffer on the
  other side. Chop sitting on a level therefore produces nothing at all, and a
  broken resistance is named as support in the alert text.
- Bands scale with each index's own ATR(14) rather than a shared point value.
  Twelve points is 6% of NIFTY's daily range and 1.5% of SENSEX's, so one
  constant is a sane buffer on one index and inside the tick noise on another —
  false breaks on BANKNIFTY and SENSEX, missed touches on SENSEX, from the same
  number. The multiples reproduce the previous NIFTY behaviour exactly. When
  ATR cannot be fetched the bands fall back to points and the page says so,
  because silently measuring three indices with one ruler is the bug itself.
- Channels are asymmetric on purpose. Telegram receives everything including
  rejected wicks; CallMeBot's WhatsApp relay receives only confirmed breaks,
  reclaims, gaps and feed-health alerts, because it throttles at roughly 25
  messages per four hours and sends plain text alone. The rolling window is
  counted locally and persisted, so a restart does not hand the process a fresh
  allowance the provider is still counting, and a spent budget degrades to
  Telegram-only rather than failing quietly.
- Feed-health alerts, because silence from a dead watcher is indistinguishable
  from silence from a quiet market. A dropped socket, a refused token, or no
  tick for ninety seconds during market hours each raise one, and the page
  states the verdict in words rather than leaving a timestamp to be decoded.
- Levels and live state persist to one JSON file per index, so a restart
  mid-session resumes rather than re-firing alerts for ground already covered.
  The session date is persisted with them: without it a restart re-ran gap
  settlement and confirmed a break that had not yet earned its hold.
- Throttling gates observations only. Confirmed breaks, reclaims and gaps are
  never suppressed by a cooldown or a daily cap, since a cap that can swallow a
  real break has made the alerting worse than none. The cooldown is per level
  *and kind*, so an approach does not silence the touch that follows it.
- Credentials come from the broker connected in Settings → Broker, re-resolved
  every session because a Fyers token expires daily. Environment variables
  remain as an override for running against another account.
- Each index's own alert bot, connected under Trade Buddy rather than shared
  with the AI console's. A level break mid-trade and a morning briefing want
  different notification settings on a phone, and silencing one must not
  silence the other. The chat is proven by delivering a welcome message to it
  before the link is stored, so a chat the bot cannot post to is never recorded
  as ready — the failure otherwise surfaces as a missing alert on a real break.
- Levels are stamped with the trading session they were marked for, and the
  watcher refuses to alert on a stamp older than the current session. Intraday
  levels are a daily artefact; without the stamp a watcher resuming on Tuesday
  would compare live price against Monday's numbers with full confidence. It
  goes quiet instead, says so on the page, and sends one notice to the channels
  rather than leaving the silence to be interpreted. The session boundary is the
  closing bell rather than midnight, and it skips weekends and holidays, so
  levels prepared on Friday evening or over the weekend belong to Monday — the
  natural time to mark them is after a close, since that is what the pivots are
  computed from.

### Changed

- `infrastructure/brokers/fyers/data_socket.py`, previously an empty
  placeholder, now holds the streaming adapter. The Fyers SDK is an optional
  extra (`uv sync --extra fyers-stream`): it pins `aiohttp==3.9.3`, which has
  no cp313 wheels on any platform, so a default dependency would make the whole
  project need a C toolchain to install. `[tool.uv] override-dependencies`
  relaxes the pin — the SDK's socket path uses `websocket-client`, never
  aiohttp.

## [1.9.0] — 2026-10-26

Gann Square-of-9 levels on the Analyse charts, the whole F&O universe in the
option-chain archive rather than indices alone, a motion pass that finally
reaches inside the charts, and the security-scan checks back to green.

### Added

**Analyse**

- Gann Square-of-9 daily levels, under a new `Levels` indicator category. Seven
  lines per session — the anchor, three rungs above and three below — held flat
  across the day and stepping at the next session's anchor. The anchor is the
  close of the last bar that *opens* strictly before session start + 15m, found
  by time rather than by counting bars, so a missing print, a feed gap or an
  exchange half-day cannot shift it onto the wrong candle. Nothing publishes
  until that window closes, and a session whose anchor never arrived carries an
  explicit gap rather than holding the previous day's level across the hole.
- On a bar coarser than its opening range the indicator declines to draw and
  says so beside the price. An indicator that silently no-ops on a 1H chart
  reads as a broken toggle.

**Accessibility**

- Charts follow `prefers-reduced-motion`. The global block in `app.css`
  flattens every CSS duration, but ECharts animates inside a canvas/SVG surface
  no stylesheet can reach, so the charts were the one part of the product
  ignoring the preference outright.

### Changed

- Chart animation defaults to 260ms rather than the ECharts default of 1000ms.
  Eighteen of the twenty-one builders in `charts/options/` never said
  otherwise, so nearly every chart settled for a full second while the
  surrounding UI moved in 120-320ms — and on a terminal that refetches on a
  timer, long enough that the next update can arrive mid-animation. A builder
  that configures animation itself keeps what it set; reduced motion overrides
  even an explicit duration, which is a preference rather than a house style.
- Every `:hover` rule is guarded behind `@media (hover: hover)` — 166 blocks
  across 92 CSS modules — so a tap on a touch device no longer leaves the hover
  state stuck until something else is pressed.
- `MARKET_INGEST_SYMBOLS=["*"]` archives the whole F&O universe instead of the
  indices alone, resolved from the catalog per tick like the index default so
  the list cannot go stale against an exchange change; pinning 200-odd names
  would not survive the first one. The quota cost is the 09:15-15:30 window
  alone, since capture returns `skipped_closed` before it fetches: ~27.5k calls
  a day against a 100k quota, not the round-the-clock figure the docstring
  assumed.
- Ingest cadence returns to the 180s default. ~220 symbols need ~28s of wall
  clock at 8 req/s, which does not fit a 60s window with room for retries.
- `backend-ci` installs `--all-extras`, for the reason security-scan.yml
  already gives for auditing them: the LLM SDKs are installed in production and
  so are in scope. mypy had been reporting 40 missing-stub errors across the
  twelve modules under `infrastructure/agent/` rather than checking them.

### Fixed

- A stock's Options Lab series drew as a straight line across the session. With
  nothing in the option-chain archive the OI service falls back to
  `live_proxy` — the 09:15 open and the live chain, two points, joined — and
  only indices were ever archived, so this was every one of the 213 stocks in
  the catalog.
- The API ran a second capture loop in its own lifespan alongside the
  standalone worker, fetching every tick twice and splitting one broker rate
  budget between them.
- The capture loop outran the quota gate and lost half the universe to our own
  limiter: 107 of 222 written. The quota manager enforces by rejection rather
  than queueing — deliberate, so an interactive caller can serve cache instead
  of blocking — but a batch has no such fallback. Spacing symbols at half the
  budget gives 222 written and 0 failed; half rather than all of it so a user's
  chart is not answered with the rate-limit error the loop itself caused.
- Capture logs why a symbol failed. `failed=[...150 symbols...]` with the
  reason discarded gave nothing to diagnose from, and a deduped handful is what
  identified the limiter as self-inflicted.

### Security

- `CVE-2026-84782` (HIGH, libssl3/openssl) in the backend image, which Debian
  had already fixed in `3.0.22-1~deb12u2`. The runtime stage installed curl but
  never upgraded base packages, so the image shipped whatever set existed when
  the base tag was last cut — the same gap `apk upgrade` closes in nginx. The
  backend and frontend images both upgrade now.
- `GHSA-27r3-jxmh-p828` (HIGH, body-parser) reached through
  `@react-router/serve > express`. It failed the node advisory check and the
  web image's container scan alike, Trivy finding it in the copied
  `node_modules`. `2.4.0` satisfies express's own `^2.2.1`, so the lockfile was
  simply behind.
- 39 Python advisories across certifi, pillow and the opentelemetry stack, all
  transitive and all with `>=` constraints. otel moves as a family — the SDK,
  exporters and instrumentation packages pin each other — so `api` alone could
  not reach the fixed 1.45.1.

## [1.8.0] — 2026-10-19

A real Relative Rotation Graph for sector rotation, the two inert Global
Settings controls wired up to something, and the three failing CI checks
greened — which meant fixing the bugs the drifted end-to-end suite had stopped
being able to report.

### Added

**Sector Rotation**

- Sector rotation is a classical Relative Rotation Graph now: RS-Ratio against
  RS-Momentum, each a z-score centred on 100, every sector carrying a tail that
  rotates clockwise through leading, weakening, lagging and improving.
  `GET /api/v1/breadth/sector-rotation/rrg` serves it at `15m`, `1h` or `1d`
  with a configurable tail length.
- The page used to plot strength against *participation* — the share of a
  sector's members advancing — because a momentum axis needs multi-period
  history and nothing stored it. The futures board archive is that history, so
  both axes are the real measure. Its depth is what decides what can be drawn,
  and the board says which limit it hit: thirteen captured sessions before the
  daily axis fills its window, two for the intraday ones. "24 of 35 periods"
  and "no sector could be priced" are different problems with different fixes.

**Future Lab**

- Flame glyph on the Future Lab header panel.

### Changed

- `--cn-bullish` / `--cn-bearish` were doing two unrelated jobs — direction (a
  price up, a sector advancing) and option side (CE vs PE) — so inverting calls
  and puts would have turned every falling price green. The meanings are
  separate now: direction keeps those tokens and the `up`/`down` chart roles
  and never follows the preference, while `--cn-call` / `--cn-put` and
  `--cn-call-series` / `--cn-put-series` carry the option side and swap under
  one `:root[data-callput='inverted']` rule.
- The `CALL_COLOR` / `PUT_COLOR` constants a dozen Options Lab pages imported
  are replaced by the chart theme's roles and a `useCallPutColors()` hook; a
  constant cannot follow a preference. Charts that asked for the `call`/`put`
  roles without drawing calls at all — advance/decline, the RRG quadrants, the
  futures heatmap, candles, the PCR reference line, the IV-HV spread — moved to
  `up`/`down`: same colours, now immune to the setting.
- Stock Watch loses its `New` chip in the Future Lab panel.
- The nginx image is scanned without a GitHub Actions layer cache. `apk
  upgrade` caches on its instruction text alone, so once a builder had run that
  layer the scanned image kept shipping the package set from whenever it was
  first built. Backend and web keep their caches, where the content moves with
  the Dockerfile and the lockfiles.

### Fixed

- Both controls on Settings → Global were inert: the preferences store wrote
  localStorage and a `data-callput` attribute nothing read, and the chart
  tooltip switch had no consumer at all.
- The tooltip preference lands in `EChart` as `showContent: false` rather than
  `show: false` — the latter drops the axis pointer and the `updateAxisPointer`
  event with it, which Gamma Exposure drives its side panel off.
- `useChartTheme` cached its palette behind a `MutationObserver` that only
  exists while a chart is mounted, so changing the setting on the chartless
  Settings page and navigating back repainted nothing. Theme switching was
  affected the same way.
- Futures Lab stock watch was hard-wired to call=red/put=green, contradicting
  the Options Lab. It follows the setting now.
- Every price, strike and greek on Stock Watch fell back to Consolas: the
  global `.cn-numeric` class asks for JetBrains Mono, the one font the app
  never self-hosted.
- Real bugs the end-to-end suite had stopped being able to report — a second
  `<main>` nested inside the one `root.tsx` already wraps every route in, in
  all three layouts; the landing drawer's `position: fixed` panel, which left
  the `<dialog>` no height, so a menu taller than the phone could not scroll
  and measured as hidden; Gamma Exposure's chart collapsing to nothing on a
  phone once the plot row stacked; and two contrast failures, the landing
  accent at 4.27:1 on a card and the settings sub-nav's active description
  against `--cn-accent-weak`.
- CI installed chromium only while `playwright.config.ts` also declares a
  firefox project, so every firefox test failed on a missing executable. Two
  flake sources closed with it: the stub API kept Node's 5s keep-alive timeout,
  which surfaced as `ECONNRESET` on whichever test sat between fetches, and the
  stub proxies now swallow a response disposed during teardown.

### Security

- `CVE-2026-77214` (HIGH, libexpat) in the nginx image, which Alpine had
  already fixed in `2.9.0-r0`. The gate was measuring a months-old `apk
  upgrade` layer rather than the package set the image actually ships.

## [1.7.0] — 2026-10-18

Realtime delivery over websockets, the Future Lab market-watch build-out, a
production deployment path with runbooks, and a sweep through the dependency
and container advisories.

### Added

**Realtime delivery**

- Websocket fan-out replaces polling for live quotes, with a browser client and
  a versioned message contract under `contracts/websocket/v1`. Wired through to
  production rather than left behind a flag.

**Future Lab**

- Market-watch page and a per-stock watch workspace: futures and chain panels,
  levels, contract compare, a trade plan, journal, alerts and events.
- Option-chain analytics for the workspace — Black-Scholes pricing, Greeks and
  derived levels — computed client-side from the chain.

**Operations**

- Deployment, backup, restore and certificate-issuance scripts under
  `scripts/operations/`, plus runbooks for local development, VPS deployment
  and production handoff.

### Changed

- Header nav collapses to five top-level items; the Options Lab mega-panel
  carries what the header no longer has room for.
- Nav-bar search panel for jumping to a module or instrument.
- Unbuilt placeholder boxes are gone from the Tools grid, and the `New` chip is
  gone from Sector Rotation — a menu full of dead entries trains readers to
  ignore it.
- Options Lab drops the `Timeseries` and `PE-CE Difference` placeholders. Both
  addresses redirect to the Lab index, so an open tab or a bookmark does not
  land on the root error page.
- The dev web container reaches the API over the compose network instead of its
  own loopback, which had failed every SSR render with `ECONNREFUSED`.

### Fixed

- Charts collapsed to 0px height in the production build.
- Premium Decay, Vega Analysis and the GAP indicator each read the chain wrong
  in ways that only showed on live data.
- The integration database now has a catalog to load, so the suite no longer
  depends on a catalog refresh having run first.

### Security

- Locked dependencies upgraded out of 24 advisories, including the critical and
  high findings under `react-router-serve`.
- Container CVEs cleared out of the base-image tooling, and `trivy-action`
  pinned to a tag that exists so the scan actually runs.

## [1.6.0] — 2026-10-01

Futures: a real instrument universe, the Future Lab build-out, institutional
flow and index internals, global markets and a pre-market screener.

### Added

**The F&O universe (`instrument_catalog`)**

- The tradeable universe is now the full NSE F&O list — 210 stocks plus the
  index contracts, 219 catalog rows — carrying lot size, strike step, tick size,
  expiry style and the broker symbols needed to quote each one.
- Refreshed daily at 07:30 IST from the exchange's public symbol master, not
  pinned in a seed migration: NSE revises the list and the lot sizes by
  circular several times a year. The master files are public, so this needs no
  broker account and spends no API quota. New worker:
  `uv run chartnexus-catalog`.
- Reference prices, index membership and front-expiry columns, each with its own
  migration, so a page can rank or group the universe without a quote call.
- Stock expiries are monthly-only and strike steps are fractional for some
  names; both are modelled rather than assumed away.

**Future Lab**

- Stocks board, market movers (board, table and heatmap views), price-vs-OI and
  a session header with a data-source badge.
- An expiry picker that takes a *series index* — 0 near month, 1 next, 2 far —
  rather than a date, so a board stays valid across a rollover.
- Build-up classification (long build-up, short build-up, long unwinding, short
  covering) from price and open-interest change, with a legend.
- Open-interest sweep worker (`uv run chartnexus-futures-oi`): the broker's
  OI endpoint takes one contract per request, so the sweep is rate-limited to a
  small slice of the broker's throughput, runs every 300s, caches for 45
  minutes, and covers two series by default. Series past that depth still show
  price, volume and range, and the page says OI was not swept for them rather
  than drawing an empty board.
- Futures board capture worker (`uv run chartnexus-futures-history`): one
  frame a minute from batched quotes into `futures_board_snapshots`, 30 trading
  days retained, with `--once`, `--prune` and a guarded `--seed <date>` that
  fabricates a full 09:15–15:30 session stamped `mock`. Live boards only —
  generated numbers are never archived.
- `futures_analytics` context: the board dashboard and the price/OI series.

**Analysis — institutional flow and index internals (`market_breadth`)**

- Six pages under Future Lab: FII/DII summary, FII/DII cash, index
  contributors, advance/decline, index weightage and sector rotation.
- FII/DII reads four real NSE files. The cash segment has no archive, so it is
  journalled locally as it is observed.
- Intraday advance/decline is derived from the futures board archive; there is
  no separate breadth store.
- Index point contribution, a diverging board and a sector-breadth chart, all
  computed from catalog weights.

**Global Index Analysis (`global_markets`)**

- `/global-index-analysis`: overnight global markets and the handoff into the
  Indian session, with GIFT Nifty and settlement sources from NSE IX, Yahoo
  quotes and charts, and a simulated source so the page works with no feed.
- A gap journal, since the overnight gap cannot be reconstructed after the fact.

**Pre-Market Screener (`pre_market`)**

- `/pre-market-screener`: gap reading, expected move, regime and composed
  pre-market view, built on the shared level and statistics helpers now in the
  shared kernel.

**Options Lab**

- Intraday max-pain with a magnet-zone gauge on the Max Pain page, backed by a
  new max-pain series service.
- The expiry picker is now shared across the Options Lab pages, and the ingest
  can archive more than the front expiry (`CN_INGEST_EXPIRIES`, bounded by the
  same 42-day horizon the picker uses) so the series charts have a real session
  for further contracts.

**Dashboard**

- A gap indicator card, replacing quick actions.
- Self-hosted company logos in `frontend/public/logos/` with a symbol avatar
  fallback; the domain table is hand-authored on purpose.

### Changed

- `instrument_catalog` is now the source of truth for symbol resolution; the
  FYERS and mock adapters, the symbol/quote/option-chain mappers and the ingest
  loop all resolve through it.
- Ingest symbol selection defaults to every index in the catalog instead of a
  hard-coded pair, and is deliberately not the whole universe: an option-chain
  fetch is one broker call per symbol per tick against a 100k/day quota.
- Nifty 50 gap card rearranged on the dashboard; the Analyse page's symbol
  picker was replaced by the shared picker.
- `docs/RUNNING.md` documents the three new workers; `README.md` and
  `docs/architecture/bounded-contexts.md` now reflect fifteen implemented
  contexts.

### Fixed

- GIFT Nifty value mismatch between the dashboard card and the global view.
- The instrument-catalog registry retries its load, so a startup DB race no
  longer kills every page that needs symbol resolution.
- Future Lab expiry-dropdown behaviour across rollovers, and several FII/DII
  parsing and display bugs.
- Ampersand tickers (`M&M`, `L&TFH`) now resolve: they survive URL and broker
  symbol construction.
- The futures expiry picker reads the exchange date from its injected clock
  instead of the wall clock, so a pinned instant actually pins it.

### Removed

- Future Lab's `intraday` and `sentiment-cycle` routes, superseded by the board
  capture and the Analysis pages.

## [1.0.0] — 2026-08-13

### Changed

**Frontend migrated from SvelteKit to React** — see `docs/MIGRATION.md`.

- `frontend/` is now React Router v8 (framework mode) on React 19 and Vite 8,
  replacing SvelteKit 2 / Svelte 5. The backend, API contract, session cookies,
  CSRF handling and the `--cn-*` design tokens are unchanged.
- A framework swap, not a redesign: a pixel-diff harness (`pnpm parity`) checks
  every screen against the SvelteKit build at six viewport widths. All 96 checks
  pass. The last SvelteKit commit is `7a3144b`.
- Component styles moved to CSS Modules; state moved from Svelte runes to
  Zustand; `@tanstack/svelte-query` to `@tanstack/react-query`.
- New reusable chart layer under `app/lib/shared/charts` — one `<EChart>` mount
  point, a lifecycle hook, and chart options as pure, testable functions.
- Removed `layerchart`, `d3-scale`, `d3-shape` and `zod`: all four were declared
  but imported nowhere.
- New server-only `API_INTERNAL_URL` tells loaders where to reach the API,
  replacing SvelteKit's `handleFetch`.

### Fixed

- `/healthz` now exists. The container healthcheck in
  `deploy/docker/frontend.Dockerfile` has always requested it, but no such route
  was ever defined, so the probe was hitting the 404 page.
- No flash of the dark theme on load for users who chose a light one; the stored
  theme is applied before first paint.
- The Open Interest chart takes its axis, grid and tooltip colours from the
  design tokens, so the `warm` and `terminal` themes render correctly. It
  previously chose between two hard-coded palettes on a dark/light boolean.
- Token refresh no longer runs during SSR, where its single-flight promise was
  shared across concurrent requests instead of being scoped to one browser tab.

### Added

**Broker connections (`broker_connections` context)**

- FYERS OAuth 2.0 connect flow, per tenant. Each tenant registers their own
  broker API application; there is no shared system-wide account.
- Six endpoints under `/api/v1/broker/fyers`: save credentials, status, connect,
  callback, disconnect, revoke.
- Credentials and access tokens are encrypted at rest with AES-256-GCM, with the
  key derived from `CN_SECURITY_ENCRYPTION_KEY` through HKDF and separated by
  purpose. Secrets are never returned to a client and never logged.
- Each ciphertext is bound to its tenant, broker, and column as GCM associated
  data, so a value copied into another row or column fails to decrypt rather
  than being accepted.
- `CN_SECURITY_PREVIOUS_ENCRYPTION_KEYS` accepts retired keys, so the encryption
  key can be rotated without stranding existing connections.
- OAuth `state` is single-use, TTL-bounded, and bound to the tenant and user
  that began the flow. Unknown, expired, replayed and mismatched states are
  rejected identically.
- Disconnect and revoke are distinct: disconnect drops the token and keeps the
  API keys; revoke drops both.
- Status is verified against the broker's profile endpoint rather than inferred
  from the presence of a token.

**Market data (`market_data` context)**

- Four endpoints under `/api/v1/market`: status, spot, option-chain, expiries,
  covering NIFTY, BANKNIFTY and SENSEX.
- Canonical option chain with put/call ratio and at-the-money strike computed
  from the listed strikes.
- Every payload carries `provenance.source` (`live` / `cached` / `mock`) and
  `age_seconds`. Degradation follows `fresh cache → live → last-good → mock` and
  the rung reached is always reported.
- A deterministic mock provider, so the application runs fully without a broker
  account.

**FYERS adapter**

- Direct HTTPS client against the v3 API — the `fyers-apiv3` SDK is deliberately
  not a dependency (see ADR 0001).
- Response mappers that parse the broker's snake_case keys and treat the
  `strike_price == -1` entry as the underlying index rather than a strike.
- Expiry dates read from the broker and normalised to ISO from four formats;
  epoch values resolve in exchange time (IST), not UTC.
- Retry with jittered backoff for timeouts, 5xx and 429 only — authentication
  failures are never retried. Circuit breaker and Redis-backed request quota.

**Frontend**

- Broker settings page with connection status, credential entry, and connect /
  disconnect / revoke.
- OAuth callback route at `/settings/broker/callback`.
- `DataSourceBadge` component distinguishing live, cached and simulated data.

**Documentation**

- [ADR 0001](docs/adr/0001-fyers-broker-integration.md) recording the four
  load-bearing decisions.
- [docs/architecture/bounded-contexts.md](docs/architecture/bounded-contexts.md)
  describing the context boundary rule and how to verify it.

### Changed

- Shared FastAPI plumbing (`get_session`, `SessionUnitOfWork`, `Principal`,
  `CurrentPrincipal`) moved from `contexts/identity/api/dependencies.py` to
  `infrastructure/transport/http/dependencies.py`. Every context's router needs
  it, so leaving it in `identity` forced other contexts to import across a
  boundary. Identity re-exports the names, so existing imports still resolve.
- UI control scale tightened to a shared `--cn-control-h` token: 40px controls
  and 14px body text, down from 52px and 16px.
- Removed the non-functional "Continue with Microsoft" button; there is no
  Microsoft identity provider behind it.

### Security

- Verified by integration test that broker secrets reach Postgres as ciphertext
  and that the plaintext appears in no column.
- Verified that an OAuth state cannot be replayed, and that one tenant cannot
  redeem a state created by another.
- Broker connections are isolated per tenant, enforced by a unique partial index
  on `(tenant_id, broker) WHERE status = 'active'`.

### Known limitations

- FYERS endpoint paths were confirmed from secondary sources; their published
  documentation is a JavaScript application and could not be read directly. All
  URLs are isolated in `infrastructure/brokers/fyers/rest_client.py` and have
  not yet been exercised against a live account.
- Streaming — the periodic poller and websocket fan-out — is not built yet.
- `ExchangeCalendar` knows weekends and session hours but not trading holidays.
- Email verification and password reset remain stubbed pending an email adapter.

## [0.1.0] — 2026-08-01

### Added

- Project skeleton: FastAPI backend, SvelteKit frontend, Docker Compose stack,
  Alembic migrations, and the architecture test suite.
- `identity` context: registration, email/password sign-in, Google SSO, JWT
  access tokens with refresh rotation and reuse detection, and session
  management over both httpOnly cookies and `Authorization: Bearer`.
