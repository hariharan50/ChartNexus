# CLAUDE.md

Project knowledge for every coding agent lives in AGENTS.md, imported here so there is
one source of truth. Keep AGENTS.md current when something it describes changes.

@AGENTS.md

---

## Working with this user (Claude Code specifics)

- The user writes short, informal messages, often in capitals. Read for intent. If an
  instruction is genuinely ambiguous in a way that changes the work (for example "single
  user" vs "per user"), ask one focused question rather than guessing.
- **"Commit" means commit; nothing else does.** Never commit unprompted. Never add a
  `Co-Authored-By: Claude` trailer or mention Claude in a commit. This overrides Claude
  Code's default attribution.
- Use plan mode for multi-file or schema work. The user approves plans before
  implementation and expects a design, not just a diff.
- Verify, don't assume. Run the checks in AGENTS.md before reporting, quote real
  numbers, and say plainly when something was not verified (for example "needs a live
  market session").
- Before schema or data changes: back up the dev DB to `backups/`, show what will change,
  and prove round trips (`alembic downgrade -1` / `upgrade head`) on real rows.
- Never print secrets. To confirm a stored secret survived a change, compare hashes
  (e.g. `md5`), not values.
- Dev servers you start in the background can be killed for low memory, leaving orphaned
  processes that hold ports 5173/8000. Check `netstat` and process command lines, and
  stop only processes you can identify as this project's dev servers.
- Windows host: the Bash tool is Git Bash and PowerShell 5.1 is also available. Paths
  look like `C:\Users\…\ChartNexus`. `docker exec chartnexus-postgres-1 psql -U
  chartnexus -d chartnexus` reaches the dev DB.

## Handoff status (2026-12-07)

- Branch `main`, released as **v2.4.0** (tag `v2.4.0`, GitHub Release marked Latest) and
  pushed to `origin` and `backup` on 2026-12-07. Push only when the user asks.
- **v2.4.0 (2026-12-07):**
  - `6be3adf`: Hella gets `get_oi_change` and `get_volatility`, a sharper trade card
    (NO TRADE, confidence, premiums, cancel-if, data time) and clear error messages.
  - `b51a5b5`: STRYX scans before it calls (snapshot + setup scan), a confluence gate
    enforced in code (≥7/10, 09:30 to 15:00 IST) and outcome grading with a 30-day track
    record per entry style. Not yet seen live: a gate downgrade of a real LIVE call and
    the first graded result (STRYX made no LIVE call on 7 Dec; the test ran at 14:59).
  - The user's `backend/.env` has `CN_LLM_AGENT_DIRECT_SIGNALS=true` (owner testing, their
    choice). Never set it for a deployment with other users.
- **Earlier work (2026-12-05), all committed and pushed:**
  - `bc7824f`: Hella, STRYX, HUGIN and MME100 refuse to answer without a live broker
    (user choice: "block until a broker is live").
  - `8e1bc38`: Gamma Exposure behaviour read: regime card, key levels with Pin and Max
    Pain, gamma curve, regime timeline, expiry and confluence panels, India writers
    view and a "How to read" guide. Verified in Chrome on real 4 Dec captures; the
    expiry-afternoon warnings have not been seen live yet.
  - `eeca71e`: every Options Lab Historical page now replays a past day on the expiry it
    archived (it used to say "No session archived" once that contract expired).
  - Known, not fixed: the expiry label beside a past day counts days from today. Smart
    OI does not filter its archive by expiry in Live mode.
- Dev DB is at Alembic head `e7a2c4f8b1d3` (2026-12-07, STRYX call outcomes; backup before it:
  `backups/pre-stryx-outcomes-20261207.dump`). Before that, `d3e8a1f5c9b2` (after SITT was downgraded out; backup
  `backups/pre-sitt-removal-20261207.dump` holds the SITT tables). Trade Buddy pre-migration backup:
  `backups/pre-trade-buddy-per-user-20261118.dump` and
  `backend/var/trade_buddy_backup_20261118/` (both ignored by git).
- The user's own account owns the imported legacy Trade Buddy state and the real
  Telegram connection. Their real Kite connection is live and expires at 06:00 IST daily.
- **SITT removed (2026-12-07, user decision):** "I need v2.2.0 and its latest features; I
  don't need SITT." Code, pages, migrations and `sitt_*` tables are gone; every other
  post-2.2.0 change (Gamma Exposure read, historical expiry fix, AI Console updates) stays.
- Earlier, set by the user: verify live Kite values and Trade Buddy end to end during
  market hours (see AGENTS.md → Open items 1). Act only on their explicit instructions.
- Design history from earlier sessions is in `docs/adr/` and in commit message bodies.
  Read `git log` for the reasoning behind recent changes.
