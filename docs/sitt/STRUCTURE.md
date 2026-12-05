# SITT — folder map

```
backend/src/chartnexus/
  contexts/sitt/
    domain/                         pure: no I/O, no framework (backtestable)
      config.py                     every threshold, weight, bucket, slot (frozen dataclasses)
      result.py                     ModuleResult, Level, Alert
      scoring.py                    −2..+2 tables, rescale to −100..+100, z-score, SMA trend
      modes.py                      PRE_MARKET / LIVE / REVIEW from the IST clock
      schedule.py                   slot table
      engines/
        global_pulse.py   (A)  macro.py (B)  adaptive_weights.py  gap.py (C)
        volatility.py     (D)  gamma.py (E)  structure.py (F)  ladder.py
        flow.py           (G)  events.py (H)  daytype.py (I)  bias.py (J)
        opening_type.py   (L)  scenarios.py (L)  grading.py (N)
      brief/  snapshot.py  schema.py  validator.py
      errors.py
    application/
      ports.py  collect.py  compute.py  brief.py  plan.py  ask.py
      live.py  review.py  backfill.py  dto.py
    api/  router.py  schemas.py  dependencies.py
  infrastructure/sitt/
    build_sitt.py                   the single sanctioned bridge
    macro/yahoo_macro_source.py  macro/fred_source.py
    nse/archive_source.py  news/rss_source.py
    feed_bridge.py  options_bridge.py  owner.py  llm_bridge.py
    notifier.py  publisher.py  health.py
  infrastructure/persistence/postgresql/{models,repositories}/sitt/
  entrypoints/  sitt_runtime.py  main_sitt.py
backend/migrations/versions/sitt/
backend/tests/unit/sitt/
backend/tests/architecture/test_sitt_no_orders.py
backend/tests/integration/postgresql/test_sitt_*.py

frontend/app/
  routes/terminal/sitt/
    route.tsx  route.module.css
    components/
      header/   FeedStatus  ModeSwitch  BiasMeter  Countdown
      MacroTicker
      panels/   Macro GlobalPulse Gap Vol Gamma Structure Flow Events DayType Brief
      LevelLadder  ModuleDrawer  AboutDrawer  AskCortex
      live/     ScenarioCards  OpeningType
      review/   JournalView  AccuracyCharts
    hooks/use-sitt-shortcuts.ts
  lib/contexts/sitt/  api.ts  queries.ts  types.ts  realtime.ts
```

## Tables (`sitt_` prefix, UTC)

| Table | Purpose |
|---|---|
| `sitt_bars_1m` | 1-minute bars (symbol, ts, ohlcv, oi), unique (symbol, ts) |
| `sitt_macro_readings` | every macro/global reading with chg_since_close, zscore, trend, danger, source |
| `sitt_chain_snaps` | option-chain snapshots with greeks |
| `sitt_module_scores` | engine outputs per trade_date/run_slot/underlying/module |
| `sitt_levels` | Level Ladder zones |
| `sitt_day_labels` | historical day types + features |
| `sitt_flows` | FII/DII cash + participant OI |
| `sitt_events` | calendar + scored headlines |
| `sitt_briefs` | AI briefs (v1, final) with snapshot + validation |
| `sitt_plans` | locked plan, one per day per underlying |
| `sitt_chat_messages` | Ask Cortex history |
| `sitt_accuracy` | prediction grading |
| `sitt_weights` | versioned adaptive + master weights, `approved` |
| `sitt_alert_log` | Telegram de-duplication and rate limiting |
| `sitt_job_runs` | slot audit |
