# ADR 0003 — SITT: Super Intelligence Trade Terminal

- **Status:** accepted
- **Date:** 2026-12-04
- **Scope:** one shared pre-market, live and review intelligence terminal for
  NIFTY and SENSEX, at `/sitt`, open to every signed-in user. It reads market data only and never places,
  reads or tracks orders, positions, holdings or margins.
- **Supersedes:** nothing.

## Context

The owner designed a pre-market terminal outside this repo (spec name "Chart
Nexus Intelligence Terminal", CIT). The spec assumed a flat `backend/terminal/`
package, APScheduler, TimescaleDB, a FastAPI websocket of its own, secrets in
env, one user, and a Discipline Guard that reads the trader's Kite orders.
ChartNexus is a bounded-context, multi-user app with its own conventions for
each of these. This ADR records how the spec is adapted.

## Decisions

1. **One bounded context, `contexts/sitt`.** `domain/` holds pure engines
   (`compute(inputs) -> ModuleResult`, no I/O) so the same code runs live and
   on backfilled history. `application/` declares ports. The only edge to other
   contexts and adapters is `api/dependencies.py → infrastructure/sitt/build_sitt.py`,
   listed in `ignore_imports`.
   *Why:* the import contracts are enforced, and pure engines are what make the
   spec's backtesting promise true.

2. **Single-user design, open to every user.** SITT is one shared terminal:
   the same computed view for everyone, with no per-user state, tenant columns
   or per-user configuration. Every signed-in user can open the page and its
   read routes. Only `POST /sitt/jobs/{job}/run` (a local-only developer tool
   that spends outbound requests on demand) is admin-only, with the role
   re-read from Postgres on each request.
   *Why:* "single user" in the owner's spec means a simple design, not a
   restricted audience (clarified 2026-12-04, superseding a first admin-only
   reading). How the per-person parts in later phases (plan lock, chat,
   alerts) behave is decided when those phases start.

3. **No broker account access at all.** The spec's Discipline Guard, trade log,
   trades-vs-plan journal and order polling are dropped. `tests/architecture/test_sitt_no_orders.py`
   fails on any order, portfolio, position, margin or GTT path under the SITT
   context or its adapters.
   *Why:* ADR 0001 and 0002 make broker access read-only market data, and the
   owner chose to drop position tracking rather than weaken that.

4. **Scheduling is a runtime loop, not APScheduler.** `entrypoints/sitt_runtime.py`
   runs an IST slot table (`domain/schedule.py`) in-process locally
   (`CN_SITT_IN_PROCESS`) and as `main_sitt.py` in production, like every other
   loop. Every slot is idempotent and recorded in `sitt_job_runs`.
   *Why:* one pattern for background work, no new dependency.

5. **Plain Postgres, no TimescaleDB.** `sitt_bars_1m` is a normal table with a
   unique (symbol, ts) key. Five years of NIFTY + SENSEX 1-minute bars is
   about 1M rows, well within plain Postgres.

6. **Realtime through the existing process.** A new topic kind
   `sitt:{UNDERLYING}` is added to `realtime_delivery`. The runtime publishes
   small "changed" events. The browser refetches through REST.
   *Why:* the same contract as `snapshots`, with one websocket per terminal.

7. **Credentials are reused, not added.** The LLM is the owner's AI Settings
   key (`build_user_chat_model`). Telegram is the owner's Trade Buddy channel.
   The only new setting is the owner's email.

8. **Market data comes through `find_market_feed()`.** It tries Kite, then
   FYERS, then mock. A module fed by mock data is shown as MOCK/STALE and is
   never counted in the Master Bias. History is backfilled from Kite
   historical in rate-limited, resumable chunks.

9. **Thresholds are code-level config.** `domain/config.py` holds every
   threshold, weight, bucket and slot as frozen dataclass defaults. Adaptive
   and master weights are versioned rows in `sitt_weights`. A new version is
   used only after the owner approves it.

10. **Numbers first, AI second.** The LLM sees only the snapshot JSON. A
    validator rejects any price, strike or level not in the snapshot. The brief
    is re-asked once, then shown with the flagged items greyed out.

## Consequences

- SITT reuses `options_analytics` (GEX, gamma flip, walls, max pain, PCR,
  greeks), `global_markets` (Yahoo source, GIFT, implied open), and
  `futures_analytics`, through the bridge only.
- Market-wide jobs spend the market-feed connection's quota. Under FYERS
  Standard limits (5/s, 50/min, 5,000/day), SITT's chain and history jobs must
  stay Kite-first. AGENTS.md open item 2 applies.
- Yahoo and NSE archives are unofficial sources. Every collector fails soft
  and is shown as STALE rather than showing a default value.
