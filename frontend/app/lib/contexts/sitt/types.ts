/** SITT — Super Intelligence Trade Terminal. Mirrors `contexts/sitt/api/schemas.py`. */

export type SittMode = 'pre_market' | 'live' | 'review';

export type FeedStatus = 'ok' | 'degraded' | 'down' | 'unknown';

export interface SittFeed {
  source: string;
  status: FeedStatus;
  checked_at: string | null;
  detail: string;
}

export type ChipUnit = 'pct' | 'bp' | 'pts';

export type ChipTone = 'bullish' | 'bearish' | 'flat';

export interface TickerChip {
  key: string;
  label: string;
  group: string;
  value: number | null;
  /** Since the last 15:30 IST India close. Basis points for yields, % otherwise. */
  change: number | null;
  unit: ChipUnit;
  zscore: number | null;
  /** A fresh move at or beyond 2σ. */
  flash: boolean;
  stale: boolean;
  /** For Indian equities: crude, yields and USD/INR up are bearish. */
  tone: ChipTone;
  data_ts: string | null;
  source: string | null;
}

export interface SittOverview {
  now: string;
  mode: SittMode;
  trade_date: string;
  next_open: string;
  seconds_to_open: number;
  feeds: SittFeed[];
  ticker: TickerChip[];
}

export type LevelKind = 'support' | 'resistance' | 'pivot' | 'band';

export interface SittLevel {
  price: number;
  name: string;
  kind: LevelKind;
  /** The module that contributed it. Ladder strength counts distinct sources. */
  source: string;
}

export interface SittAlert {
  code: string;
  message: string;
  severity: 'info' | 'warning' | 'critical';
}

/** One engine's output. `score` is −100..+100, or null when stale or not directional. */
export interface SittModule {
  module: string;
  underlying: string;
  run_slot: string;
  score: number | null;
  label: string;
  confidence: number;
  stale: boolean;
  data_ts: string | null;
  items: Record<string, unknown>[];
  levels: SittLevel[];
  alerts: SittAlert[];
  payload: Record<string, unknown>;
}

export interface LadderZone {
  low: number;
  high: number;
  side: 'above' | 'below' | 'at';
  strength: number;
  sources: string[];
  levels: SittLevel[];
}

export interface SittSnapshot {
  underlying: string;
  /** The session prepared for: today until the close, then the next trading day. */
  trade_date: string;
  computed_at: string;
  /** The previous session's close. */
  reference: number | null;
  reference_day: string | null;
  modules: SittModule[];
  ladder: LadderZone[];
}
