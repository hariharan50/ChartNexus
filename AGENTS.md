# ChartNexus — guide for coding agents

ChartNexus is an NSE/BSE **options and futures analytics** web app (Options Lab,
Future Lab, OI tools, breadth, AI agents, the Trade Buddy level-alert watcher). Each
user brings **their own broker** (Zerodha Kite or FYERS) for live market data. It is
being prepared for release as a multi-user SaaS.

Read this file before changing anything. Deeper material lives in `docs/` — start
with [`docs/RUNNING.md`](docs/RUNNING.md) and
[`docs/runbooks/local-development.md`](docs/runbooks/local-development.md).

---

## Stack and layout

| Part | Tech | Where |
| --- | --- | --- |
| Backend | Python ≥ 3.13, FastAPI, SQLAlchemy 2 async, Alembic, managed by **uv** | `backend/` |
| Frontend | React Router 8 (framework mode), React 19, Vite 8, TanStack Query, Zustand, CSS Modules, **pnpm** | `frontend/` |
| Database | PostgreSQL 18 (uses built-in `uuidv7()`) | container, host port **5433** |
| Cache / pub-sub | Redis | container, host port **6381** |
| Realtime | websocket fan-out process | port **8001**, browser path `/ws` |
| Deploy | Docker Compose on one VPS, nginx, certbot | `deploy/`, `scripts/operations/` |

```
backend/src/chartnexus/
  contexts/<name>/{domain,application,api}   one bounded context each — see below
  infrastructure/                             adapters: brokers, persistence, notifications, …
  entrypoints/                                API app, workers, CLIs (main_*.py, *_runtime.py)
  bootstrap/                                  settings (CN_* env), container, route registry
  shared_kernel/                              ids, base errors, tiny shared types
backend/migrations/versions/<context>/        Alembic migrations, one folder per context
backend/tests/{unit,architecture,integration}/
frontend/app/routes/…                         pages; frontend/app/lib/contexts/… API wrappers
docs/                                         ADRs, runbooks, RUNNING.md, schema reference
```

## Running locally (Windows dev machine)

**Run the API and the web app on the host, not in their containers.** The `web`
container never hot-reloads on Windows, and if a container and a host process both hold
5173/8000, `localhost` reaches either at random (502s, lost sessions). If the `api`/`web`
containers are up: `docker compose stop web api`.

```bash
docker compose -f deploy/compose/compose.yml up -d      # postgres + redis
docker compose --profile full up -d realtime            # websocket (optional)
cd backend && uv run alembic upgrade head               # schema
cd backend && CN_MARKET_INGEST_IN_PROCESS=false uv run uvicorn chartnexus.entrypoints.main_api:create_app --factory --reload --port 8000
cd backend && CN_MARKET_INGEST_ALLOW_MOCK=true CN_MARKET_SNAPSHOT_INTERVAL_SECONDS=60 uv run chartnexus-ingest
cd frontend && pnpm dev                                 # http://localhost:5173 (strictPort)
```

- In `local`, the API runs every background loop **in-process** (catalog, futures OI,
  futures board, HUGIN, MME100, report, Trade Buddy). Each has a `CN_*_IN_PROCESS`
  switch for when it is run standalone.
- Health: `GET /health/live`, `/health/ready`. API routes are under `/api/v1/…`;
  plain `/health` is a 404. Swagger at `/docs` (local only).
- **Port already in use** → almost always an orphaned earlier server. Find it with
  `netstat -ano | findstr :5173` (or `:8000`), check the command line, then stop it.
- This machine runs low on RAM; long-lived dev processes can be killed for memory.
  If the app goes down, check the processes before debugging the code.

## Checks — run before saying "done"

```bash
cd backend  && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
cd backend  && uv run pytest tests/unit tests/architecture          # ~2,400 tests, no containers
cd backend  && uv run pytest tests/integration -m integration       # needs postgres + redis
cd frontend && pnpm lint && pnpm typecheck && pnpm test             # ~1,520 vitest tests
cd backend  && uv run alembic check                                 # models vs migrations drift
```

`task check` (go-task) wraps lint + types + unit tests. Notes:

- **Integration tests use the real dev database** (`localhost:5433/chartnexus`). They
  create throwaway users and unique symbols, so they don't touch real data, but they
  leave rows behind. Build test apps with every background loop off (see
  `tests/integration/postgresql/test_trade_buddy_per_user.py`), or a test run can
  watch and alert on real levels.
- On Windows a few integration tests may report `PytestUnraisableExceptionWarning …
  unclosed transport`. That's an asyncio socket warning, not an app failure. Re-run with
  `-W "ignore::ResourceWarning" -W "ignore::pytest.PytestUnraisableExceptionWarning"`.

## Architecture rules (enforced — the build fails if broken)

- **Bounded contexts never import each other.** A context needing another's services
  imports exactly one `infrastructure/<x>/build_*.py` bridge from its
  `api/dependencies.py`. That edge is listed in `ignore_imports` in
  `backend/pyproject.toml`. See
  [`docs/architecture/bounded-contexts.md`](docs/architecture/bounded-contexts.md).
- `domain/` imports no framework, driver or vendor SDK. Ports are `Protocol`s in
  `application/ports.py`; adapters live in `infrastructure/`.
- Infrastructure never imports `entrypoints/` or the container.
- Vendor SDKs are confined to their adapter directory (`tests/architecture/test_vendor_imports.py`).
- **Broker access is read-only.** The Kite adapter may contain no order, portfolio,
  margin or GTT path (`tests/architecture/test_kite_read_only.py`). Never add trading.
- Background loops live in `entrypoints/<name>_runtime.py`, shared by the standalone
  `main_<name>.py` and the API's local in-process task.

## Brokers and market data

- Two brokers: **Kite** ([ADR 0002](docs/adr/0002-kite-broker-integration.md)) and
  **FYERS** ([ADR 0001](docs/adr/0001-fyers-broker-integration.md)). A user can save keys
  for both; only **one** connection is active per tenant.
- Market-wide jobs (option-chain ingest, futures OI sweep, futures board, Trade Buddy)
  use `find_market_feed()`: any tenant's active, **unexpired** Kite connection, else
  FYERS, else the mock feed. Per-request reads use the caller's own connection.
- **Kite tokens expire at 06:00 IST every day**: the user reconnects each morning.
- **FYERS cut its free-plan limits (Oct 2026):** Data APIs on Standard allow **5/s, 50/min,
  5,000/day**. Prime (₹499/month) allows 10/s, 500/min, 500,000/day. Exceeding the
  per-minute limit more than 3 times a day **blocks the account for the day**. The code
  still assumes 8/s and 100k/day and has no per-minute guard. See open items.
- Every payload carries `provenance.source` (`live` / `mock` / …). Production refuses
  `CN_BROKER_PROVIDER=mock`.
- **The AI agents never read mock prices.** Hella, STRYX, HUGIN and MME100 answer only
  when the caller's own broker is live (`infrastructure/agent/langgraph/market_liveness.py`,
  `TenantProviderResolver.is_live`). Otherwise availability reports `live_data: false`,
  ask/stream endpoints return a "connect your broker" message (409 or one SSE error
  frame) without calling the LLM, and the HUGIN hourly and MME100 morning loops skip
  that tenant. The Daily Report PDF is not gated (it labels mock data itself).
- The option-chain archive never mixes real and simulated data for one symbol-day. Live
  data arriving after mock purges that day's mock frames; mock after live is skipped.

- **Hella's toolset** (`infrastructure/agent/langgraph/tools.py`, names in
  `contexts/copilot/domain/skills.py`): spot, futures, OHLC, previous day, chain summary,
  max pain/PCR, gamma, indicators, market status, plus `get_oi_change` (per-strike
  writing/unwinding over the last N minutes, from the Multi OI archive; maths in
  `domain/oi_change.py`) and `get_volatility` (India VIX, ATM IV, skew, premiums near ATM,
  straddle move, cheap/expensive verdict; maths in `domain/volatility.py`). The trade card
  (```trade block, `answer-format.ts`) accepts `NO TRADE`, `confidence`, `premium_*`,
  `cancel_if` and `as_of`.
- **Direct signals:** `CN_LLM_AGENT_DIRECT_SIGNALS=true` makes Hella state plain BUY/SELL
  calls (no "illustrative" framing, no disclaimer). Default **false**; it is for the owner
  testing on their own account only. Never turn it on for a deployment with other users
  (Open items 3, SEBI).

## STRYX: scan, gate, grade

- **Tools** (`infrastructure/agent/langgraph/stryx_tools.py`): `get_market_snapshot` (one
  call for the whole board) and `get_setup_scan`, which fetches 5m/15m/1h candles plus OI
  flow, walls, net GEX and VIX/IV and computes everything in pure domain code:
  `contexts/stryx/domain/structure.py` (swings, BOS/CHoCH, sweeps, ATR, ADX, expansion)
  and `confluence.py` (score out of 10 per direction, style triggers, time filter, gate).
- **The gate runs after the answer** (`stryx_agent._gate_tail`): a LIVE call with no scan
  this turn, a score under `LIVE_THRESHOLD` (7; 8 for a weak style), or outside 09:30 to
  15:00 IST (14:30 on expiry day) gets a `Gate:` line and a final `Status: WATCHING`.
  The journal and the UI both take the **last** Status line. Don't trust the model to
  enforce a number the code can compute.
- **Grading** (`domain/grading.py`, `StryxService.grade_pending`): LIVE calls store their
  underlying levels (`stryx_calls.entry_low … target2_level`, migration `e7a2c4f8b1d3`).
  Before each scan and on `GET /journal/today` the service grades ungraded calls from the
  last 7 days against 1-minute bars (`infrastructure/stryx/price_bars.py`, never mock
  bars). A bar touching stop and target counts as the stop. Target 1 stays provisional
  until the session closes. Grading is capped at 8 s and never blocks a scan.
- **Track record**: 30 days per entry style, triggered calls only; a style with ≥10 graded
  calls winning <40% is "weak". It goes into STRYX's prompt and raises its gate.
- `CN_LLM_AGENT_DIRECT_SIGNALS` also drops STRYX's paper-trade wording.

## Options Lab: Historical mode and Gamma Exposure

- **Historical mode replays the expiry the day archived.** The archive holds the
  contract the ingest worker followed that day (the nearest then). Every service with a
  `trade_date` calls `session.archived_chain(chain, snaps, requested=expiry)` before
  `for_expiry`: with no expiry named, it re-points the chain at the expiry that session
  recorded most and drops today's live rows and spot. A named expiry is never swapped
  (empty is the honest answer). Live mode filters by today's chain, unchanged. A new
  Options Lab service with a Historical mode must do the same.
- **Gamma Exposure** (`/options/gamma-exposure`) reads the *kind of day*, not its
  direction. Maths in `domain/gex_math.py`: Black-Scholes gamma per strike's own IV,
  `gamma × OI (units) × S² × 1%`, values in crore; the flip is the re-priced
  zero-gamma spot, and `net_gex_curve` draws that repricing. `domain/gex_regime.py`:
  positive above the flip, negative below, `mixed` when spot is within **0.1%**
  (`FLIP_BAND`) of it or the total disagrees; flip crossings use the same band (raw
  sides reported 13 "changes" on a quiet real morning). The frontend mirrors it as
  `FLIP_BAND` in `gex-data.ts`; keep the two equal.
- Payload cache key is `lab:gex:v2` (12 s TTL); bump the version when the frame shape
  changes. Frames carry pin strike, max pain, PCR, minutes to expiry, ATM concentration,
  regime and the curve; the payload carries `is_expiry_day` and `events`.
- Page copy describes conditions and is marked educational: never a buy/sell call (see
  Open items 3, SEBI). The "India writers" sign model is client-side only; the regime
  always uses the dealer convention.

## Trade Buddy (per user)

Each user marks their own levels and gets alerts on **their own** Telegram bot and
WhatsApp (CallMeBot), connected in the app.

- State: one Postgres row per (user, index) in `trade_buddy_watch_states`, a JSON
  document read and written by `PostgresLevelStore` with `SELECT … FOR UPDATE`.
- Channels: `trade_buddy_channels`. The secret **and** the target (chat id / phone)
  are AES-256-GCM, bound by AAD to `trade_buddy:{user}:{channel}:{secret|target}`, and
  never returned in full (the API masks them to their last 4 characters).
- Worker: one shared feed socket; each tick goes concurrently to every user's engine for
  that index. `CoalescingLevelStore` batches per-tick writes; `SessionAtrCache` makes one
  ATR call per index per day.
- There are **no alert credentials in `.env`**. The old `CN_TRADE_BUDDY_TELEGRAM_*` /
  `…_WHATSAPP_*` variables are ignored.
- `uv run chartnexus-trade-buddy import-legacy --email <user>` copies old single-operator
  JSON files into one account.

## SITT was removed (2026-12-07)

The SITT terminal (`/sitt`, added in `bca086e` after v2.2.0) was removed at the owner's
request, with its code, migrations and `sitt_*` tables (backup:
`backups/pre-sitt-removal-20261207.dump`). Don't bring it back unless the owner asks.

## Admins and the API monitor

- Every sign-up is `owner` of its own workspace (a normal user). **`admin`** is
  a platform role on top, granted or revoked **only** on the server:
  `uv run chartnexus-admin list | grant --email X | revoke --email X | audit`.
  Never add a web route that changes roles. Rules (in
  `contexts/identity/application/admin_roles.py`): active accounts only, at
  most `CN_AUTH_ADMIN_MAX_COUNT` (default 3), never the last admin, sign-out on
  every change, audit in Redis `cn:admin:audit` + a log line.
- Admin endpoints (`/api/v1/admin/*`) re-read the role from Postgres on every
  request; the JWT's roles are not trusted for them.
- The API monitor times every call through `container.http` via
  `MonitoredTransport` (`infrastructure/observability/api_monitor/`). Calls
  are labelled by the `api_call_origin` context var: in-process loops by task
  name, page requests by path, standalone workers by process name. Redis keys
  `cn:apimon:*` expire on their own (25 h minute, 8 d hourly). Only labels and
  timings are stored: never a query string, header or token. Keep it that way
  when adding a provider (`classify.py`).

## Database and migrations

- Alembic, one folder per context under `backend/migrations/versions/`. **Current head:
  `e7a2c4f8b1d3`** (STRYX call outcomes, on top of `d3e8a1f5c9b2` Trade Buddy per user; SITT's five migrations were removed with it on
  2026-12-07). Models are auto-discovered.
- The database URL env var is **`CN_DB_URL`** (prefix `CN_DB_`). Point Alembic at a scratch
  copy with it before a round-trip test; a wrong name silently targets the dev DB.
- Every migration starts with the repo's checklist header: safe while the old release
  runs? indexes concurrent? does downgrade reverse upgrade? Copy an existing one.
- Migration `d3e8a1f5c9b2` encrypts data in place, so it needs
  `CN_SECURITY_ENCRYPTION_KEY`.
- Back up before schema work: `docker exec chartnexus-postgres-1 pg_dump -U chartnexus
  -d chartnexus --format=custom > backups/<name>.dump` (`*.dump` is git-ignored).
- `docs/sqldb/postgres_db_creation.sql` is a generated schema **reference**. Create
  databases with `alembic upgrade head`, never with that file.

## Secrets and security

- `CN_SECURITY_ENCRYPTION_KEY` encrypts every broker credential, LLM key and alert
  channel. Losing it makes them unreadable; rotate with
  `CN_SECURITY_PREVIOUS_ENCRYPTION_KEYS`.
- Never print, log, or put into an error message a token, API key, chat id or phone
  number. Several providers put credentials in the URL (CallMeBot query string,
  Telegram bot path), so rebuild `httpx` errors without the URL (`from None`), as the
  senders in `infrastructure/trade_buddy/` and `notifications/` do.
- Never commit `.env*` files (only the `*.example` templates), `backups/` or `backend/var/`.

## Git and collaboration rules (from the repo owner)

- **Commit only when the user explicitly says "commit".** Finishing work, "continue"
  or "go ahead" is not permission.
- **No AI attribution in commits.** No `Co-Authored-By` trailer and no mention of
  Claude/AI in messages. Commits must look authored solely by the user.
- **Never run `git reset`, `git stash`, `git checkout .`, `git clean` or force-push**
  without asking first. The working tree may hold the user's uncommitted work.
- Work on `main` unless told otherwise. Remotes: `origin` and `backup`; push to both,
  and only when asked.
- Commit messages: conventional style (`fix(scope): …`, `feat(scope): …`, `docs: …`),
  with a body explaining **why**, including how it was verified.
- Before a destructive data operation (deleting rows, dropping tables, downgrading a
  migration on the dev DB) explain what will happen and confirm with the user.
- When the user asks for an explanation first, explain and stop. Don't start
  changing code until they say so. For larger work, propose a plan first.

## Production

- One VPS: `deploy/compose/compose.prod.yml` + `.env.production` (from
  `.env.production.example`) + `scripts/operations/deploy.sh`. Read
  [`docs/runbooks/vps-deployment.md`](docs/runbooks/vps-deployment.md) and
  [`docs/runbooks/production-handoff.md`](docs/runbooks/production-handoff.md) (its "Do not
  undo these" section) before touching deployment files.
- `x-backend-env` in `compose.prod.yml` is an **explicit list**. A setting reaches
  containers only if it is named there *and* documented in `.env.production.example`.

## Open items (as of 2026-12-05)

1. **Live verification**: compare live Kite values with Kite's own terminal during
   market hours (spot, futures + OI, futures board, option chain incl. OI change,
   history), and run a live Trade Buddy check: two users, one feed, alerts on each
   user's own channels. Also watch Gamma Exposure live through an expiry afternoon:
   the squeeze-watch and pin-risk warnings (after 13:30 IST) are only unit-tested.
2. **FYERS limits**: the quota settings are outdated and there's no per-minute guard.
   Researched ways to cut usage, none implemented yet:
   - skip the futures-OI sweep on FYERS (Kite only)
   - a shared short-lived cache per instrument for page reads
   - futures quote from the catalog's `front_expiry` instead of a whole option chain
   - socket prices
   - fewer ingest symbols, slower board capture
   - enforce the per-plan limits

   The user still has to say which FYERS plan they're on and FYERS's role (full source
   or backup).
3. **SaaS readiness**:
   - market-wide jobs serve every user from one user's broker connection. That
     redistributes broker data and spends one user's quota, so it needs a licensed data
     vendor or strictly per-user data.
   - SEBI Research Analyst registration likely applies to STRYX / signals /
     recommendation features.
   - no payment flow.
4. `ExchangeCalendar` takes a holiday set but nothing fills it for market-wide jobs.
5. Ops gaps: no metrics (`metrics.py` and `prometheus.yml` are empty), no off-site
   backups, 4 empty CI workflows, no uptime monitor.
6. ~~`FOCIT` and `NIFTYFPI` run on mock data under Kite.~~ Fixed 2026-12-07: Kite lists
   both (monthly options on NFO / BFO); `INDEX_SPOTS` now maps their spots to
   `NSE:NIFTY FPI 150` and `BSE:BSE FOCUSED IT`. Any page on simulated prices now says so
   under the instrument picker.
