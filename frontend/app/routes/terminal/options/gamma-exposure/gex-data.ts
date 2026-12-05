/**
 * Wire types and pure derivations for the Gamma Exposure tool.
 *
 * The endpoint ships a full session of per-strike exposure in one payload, so
 * the strike filter and the time scrub are both applied here — neither costs a
 * round trip. Same trade as the Put-Call Ratio tool, for the same reason: what
 * the server sends is small enough that the client can afford to hold it all.
 *
 * Everything is pure, so the arithmetic is testable without a canvas.
 */

import { apiFetch } from '$shared/api/client';

/** One capture's profile, with the four levels read off it. */
export interface GexFrame {
  t: string;
  spot: number;
  atm: number | null;
  /**
   * Aligned to {@link GexView.strikes}, in **crore per 1% move in spot**.
   *
   * Signed for the dealer view: calls positive, puts negative. The server owns
   * both the unit and the sign so two clients cannot disagree about them.
   */
  call_gex: number[];
  put_gex: number[];
  net_total: number;
  abs_total: number;
  /** Every level is nullable — a one-sided book genuinely has no wall. */
  call_wall: number | null;
  put_wall: number | null;
  gamma_flip: number | null;
  net_cross: number | null;
  // -- behaviour reads (absent from a pre-v2 server) --
  /** The strike holding the most gamma either side: the pin candidate. */
  pin_strike?: number | null;
  max_pain?: number | null;
  pcr?: number | null;
  /** Minutes to the 15:30 IST expiry bell. */
  minutes_to_expiry?: number | null;
  /** Share (0-1) of all gamma within two strikes of spot. */
  atm_concentration?: number;
  regime?: Regime;
  regime_basis?: 'flip' | 'total';
  /** Total net GEX (Cr / 1%) if spot stood at each level: `[level, value]`. */
  curve?: [number, number][];
}

export type Regime = 'positive' | 'negative' | 'mixed' | 'unknown';

/** A capture at which spot moved to the other side of the gamma flip. */
export interface GexFlipEvent {
  t: string;
  before: 'above' | 'below';
  after: 'above' | 'below';
  spot: number;
  flip: number;
}

export interface GexView {
  instrument_id: string;
  symbol: string;
  expiry_date: string | null;
  lot_size: number | null;
  spot: number;
  atm_strike: number | null;
  open_ts: string;
  now_ts: string;
  data_quality: 'intraday' | 'empty';
  open_is_estimated: boolean;
  /** 0–1. Below 1, some legs had no quoted volatility and contributed zero. */
  iv_coverage: number;
  strikes: number[];
  t: string[];
  frames: GexFrame[];
  is_expiry_day?: boolean;
  events?: GexFlipEvent[];
}

export function getGex(
  instrument: string,
  opts: { date?: string | undefined; expiry?: string | undefined } = {},
  fetcher?: typeof fetch
): Promise<GexView> {
  return apiFetch<GexView>({
    url: `/options-lab/gex/${encodeURIComponent(instrument)}`,
    params: {
      ...(opts.date ? { date: opts.date } : {}),
      ...(opts.expiry ? { expiry: opts.expiry } : {})
    },
    fetcher
  });
}

/** How the chart arranges the profile. */
export type GexLayout = 'horizontal' | 'vertical' | 'callPut';

export const LAYOUTS: readonly { value: GexLayout; label: string }[] = [
  { value: 'horizontal', label: 'Horizontal' },
  { value: 'vertical', label: 'Vertical' },
  { value: 'callPut', label: 'Call-Put' }
];

/** Strikes either side of ATM the sidebar offers. */
export const STRIKE_FILTERS: readonly { label: string; value: 'all' | number }[] = [
  { label: 'All', value: 'all' },
  { label: '5', value: 5 },
  { label: '10', value: 10 },
  { label: '20', value: 20 }
];

/** One strike's row, once the window and the frame have both been applied. */
export interface GexBar {
  strike: number;
  callGex: number;
  putGex: number;
  net: number;
  abs: number;
}

/**
 * The rows to draw: one frame, narrowed to the chosen strikes.
 *
 * `visible` is a set of strike prices rather than indices so the caller can
 * build it with the same `withinWindow` the other Options Lab pages use, and
 * the two windows are guaranteed to agree.
 */
/**
 * How the bars are signed.
 *
 * `dealer`: the standard (US) convention, dealers long calls and short puts, so
 * calls are positive and puts negative. `writers`: the Indian reality, where
 * the sellers (prop desks, HFTs, FPIs) are usually short gamma on *both* sides,
 * so every strike is drawn as negative exposure and the deepest bars are the
 * strikes writers will defend hardest.
 */
export type SignModel = 'dealer' | 'writers';

export const SIGN_MODELS: readonly { value: SignModel; label: string }[] = [
  { value: 'dealer', label: 'Dealer convention' },
  { value: 'writers', label: 'India writers' }
];

export function frameBars(
  strikes: number[],
  frame: GexFrame,
  visible: Set<number>,
  model: SignModel = 'dealer'
): GexBar[] {
  const bars: GexBar[] = [];
  for (let i = 0; i < strikes.length; i++) {
    const strike = strikes[i]!;
    if (!visible.has(strike)) continue;
    const rawCall = frame.call_gex[i] ?? 0;
    const rawPut = frame.put_gex[i] ?? 0;
    const callGex = model === 'writers' ? -Math.abs(rawCall) : rawCall;
    const putGex = model === 'writers' ? -Math.abs(rawPut) : rawPut;
    bars.push({
      strike,
      callGex,
      putGex,
      net: callGex + putGex,
      // Recomputed from the two sides rather than sent: it is |call| + |put| by
      // definition, and a third array per frame would be a second source of
      // truth for a figure that cannot disagree with its own inputs.
      abs: Math.abs(callGex) + Math.abs(putGex)
    });
  }
  return bars;
}

/** One line of the readout panel: what it is, what it reads, and the colour it is drawn in. */
export interface GexReadoutRow {
  label: string;
  value: number;
  color: string;
}

/**
 * The rows the readout panel shows for one strike.
 *
 * Derived from the same three inputs the chart's series list is built from, so
 * the panel can never name a series that is not on screen: hide ABS GEX and its
 * row goes with it. Pure, and colour-agnostic — the caller passes the palette
 * it actually painted with rather than this module guessing at it.
 */
export function readoutRows(
  bar: GexBar,
  input: {
    layout: GexLayout;
    showNet: boolean;
    showAbs: boolean;
    callColor: string;
    putColor: string;
    absColor: string;
  }
): GexReadoutRow[] {
  const rows: GexReadoutRow[] = [];

  if (input.showNet && input.layout === 'callPut') {
    rows.push(
      { label: 'Call GEX (Cr)', value: bar.callGex, color: input.callColor },
      { label: 'Put GEX (Cr)', value: bar.putGex, color: input.putColor }
    );
  } else if (input.showNet) {
    // The net bar is coloured by its own sign, so the swatch has to be too —
    // a green dot beside a negative number is worse than no dot.
    rows.push({
      label: 'Net GEX (Cr)',
      value: bar.net,
      color: bar.net >= 0 ? input.callColor : input.putColor
    });
  }

  if (input.showAbs) {
    rows.push({ label: 'ABS GEX (Cr)', value: bar.abs, color: input.absColor });
  }

  return rows;
}

/**
 * Compact exposure for an axis or a headline: `6.22 Cr`, `44.09 L Cr`.
 *
 * The wire unit is already crore, so this only groups: `L Cr` at a lakh crore,
 * `K Cr` at a thousand. Values below a crore print in lakh so a quiet strike
 * does not round away to `0.00 Cr`.
 */
export function fmtGex(crore: number): string {
  const abs = Math.abs(crore);
  const sign = crore < 0 ? '-' : '';
  if (abs >= 1e5) return `${sign}${(abs / 1e5).toFixed(2)} L Cr`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(2)} K Cr`;
  if (abs >= 1) return `${sign}${abs.toFixed(2)} Cr`;
  if (abs >= 0.01) return `${sign}${(abs * 100).toFixed(2)} L`;
  return `${sign}0`;
}

/** Same as {@link fmtGex} but always prefixes a `+` on non-negatives. */
export function fmtGexSigned(crore: number): string {
  return (crore >= 0 ? '+' : '') + fmtGex(crore);
}

/** A strike price for a label or a marker chip. */
export function fmtStrike(strike: number): string {
  return strike.toLocaleString('en-IN', { maximumFractionDigits: 2 });
}

/** `11 Aug 2026 (5d)` — the expiry with how long is left on it. */
export function expiryLabel(iso: string | null): string {
  if (!iso) return 'Nearest expiry';
  const date = new Date(iso);
  const days = Math.max(0, Math.round((date.getTime() - Date.now()) / 86_400_000));
  const label = new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric'
  }).format(date);
  return `${label} (${days === 0 ? 'today' : `${days}d`})`;
}

/** The four reference levels of one frame, in the order the page reads them. */
export interface GexLevel {
  id: 'callWall' | 'putWall' | 'gammaFlip' | 'netCross' | 'pinStrike' | 'maxPain';
  label: string;
  /** What the level does to price, in two or three words. */
  role: string;
  /** `null` when this frame's book has no such level. */
  strike: number | null;
  /** Signed distance from spot, in points. `null` follows `strike`. */
  gap: number | null;
  hint: string;
}

export function frameLevels(frame: GexFrame | undefined): GexLevel[] {
  const gap = (strike: number | null) =>
    strike === null || frame === undefined ? null : strike - frame.spot;

  return [
    {
      id: 'callWall',
      label: 'Call Wall',
      role: 'Resistance',
      strike: frame?.call_wall ?? null,
      gap: gap(frame?.call_wall ?? null),
      hint: 'Heaviest call gamma — dealer hedging tends to cap a rally here.'
    },
    {
      id: 'putWall',
      label: 'Put Wall',
      role: 'Support (fragile)',
      strike: frame?.put_wall ?? null,
      gap: gap(frame?.put_wall ?? null),
      hint: 'Heaviest put gamma — hedging tends to cushion a fall here, but a break speeds the selling up.'
    },
    {
      id: 'gammaFlip',
      label: 'Gamma Flip',
      role: 'Regime line',
      strike: frame?.gamma_flip ?? null,
      gap: gap(frame?.gamma_flip ?? null),
      hint: 'Where the book turns net long gamma. Below it, hedging amplifies moves.'
    },
    {
      id: 'netCross',
      label: 'Net GEX Cross',
      role: 'Profile turns',
      strike: frame?.net_cross ?? null,
      gap: gap(frame?.net_cross ?? null),
      hint: 'Where the per-strike profile changes sign — call interest starts to outweigh put.'
    },
    {
      id: 'pinStrike',
      label: 'Pin Strike',
      role: 'Pin candidate',
      strike: frame?.pin_strike ?? null,
      gap: gap(frame?.pin_strike ?? null),
      hint: 'The strike with the most gamma on either side. Writers defend it hardest; on expiry day price tends to be dragged back to it.'
    },
    {
      id: 'maxPain',
      label: 'Max Pain',
      role: 'Expiry magnet',
      strike: frame?.max_pain ?? null,
      gap: gap(frame?.max_pain ?? null),
      hint: 'Where option writers lose the least at expiry. GEX shows where their hedging pressure is; Max Pain shows where they would like price to finish.'
    }
  ];
}

// -- the behaviour read -------------------------------------------------------

/** What each regime means for the day, in plain words. Educational, not a call. */
export const REGIME_COPY: Record<
  Regime,
  { title: string; tagline: string; expect: string[]; buyers: string; sellers: string }
> = {
  positive: {
    title: 'Positive gamma',
    tagline: 'Range-bound, pinned day',
    expect: [
      'Hedgers sell rallies and buy dips, which damps moves.',
      'Mean reversion: breakouts tend to fail and fade back.',
      'Price is drawn toward the big gamma strikes.',
      'IV tends to ease and premium decays.'
    ],
    buyers: 'Option buyers: theta works against you while price goes nowhere; size small or wait.',
    sellers: 'Option sellers: the conditions that favour selling premium, within the walls.'
  },
  negative: {
    title: 'Negative gamma',
    tagline: 'Trending, fast day',
    expect: [
      'Hedgers sell into falls and buy into rises, which pushes moves further.',
      'Breakouts follow through; gap-and-go days happen.',
      'Candles get sharp and intraday ranges widen.',
      'IV tends to rise.'
    ],
    buyers: 'Option buyers: the conditions where both delta and IV can work for you.',
    sellers: 'Option sellers: moves can run past the walls; risk is larger than usual.'
  },
  mixed: {
    title: 'At the flip',
    tagline: 'In transition',
    expect: [
      'Spot is sitting on the flip, or its side and the book total disagree.',
      'Expect two-way, choppy trade until one side wins.',
      'A move clearly away from the flip (more than 0.1%) sets the type of day.'
    ],
    buyers: 'Option buyers: wait for the regime to resolve.',
    sellers: 'Option sellers: wait for the regime to resolve.'
  },
  unknown: {
    title: 'No regime read',
    tagline: 'Not enough gamma to judge',
    expect: ['The book has no flip and nets to zero, often because volatility was not quoted.'],
    buyers: '',
    sellers: ''
  }
};

export interface RegimeRead {
  regime: Regime;
  basis: 'flip' | 'total';
  /** Spot minus the flip, in points and percent; `null` without a flip. */
  flipGap: number | null;
  flipGapPct: number | null;
}

/** Within this share of spot of the flip, the book is in transition. Matches the server. */
export const FLIP_BAND = 0.001;

export function regimeRead(frame: GexFrame): RegimeRead {
  const flip = frame.gamma_flip;
  const regime: Regime =
    frame.regime ??
    (flip !== null && Math.abs(frame.spot - flip) <= frame.spot * FLIP_BAND
      ? 'mixed'
      : flip !== null
        ? frame.spot >= flip
          ? 'positive'
          : 'negative'
        : frame.net_total > 0
          ? 'positive'
          : frame.net_total < 0
            ? 'negative'
            : 'unknown');
  const flipGap = flip === null ? null : frame.spot - flip;
  return {
    regime,
    basis: frame.regime_basis ?? (flip === null ? 'total' : 'flip'),
    flipGap,
    flipGapPct: flipGap === null || flip === null || flip === 0 ? null : (flipGap / flip) * 100
  };
}

/** The band between the two walls: where hedging tends to hold price. */
export function expectedRange(
  frame: GexFrame
): { low: number; high: number; width: number; inside: boolean } | null {
  const { put_wall: low, call_wall: high } = frame;
  if (low === null || high === null || high <= low) return null;
  return { low, high, width: high - low, inside: frame.spot >= low && frame.spot <= high };
}

/** The `n` strikes holding the most gamma either side: the most defended. */
export function defendedStrikes(bars: GexBar[], n = 3): number[] {
  return [...bars]
    .filter((bar) => bar.abs > 0)
    .sort((a, b) => b.abs - a.abs)
    .slice(0, n)
    .map((bar) => bar.strike);
}

/** `2d 4h`, `3h 20m`, `45m` — time left to the expiry bell. */
export function fmtMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return '—';
  if (minutes <= 0) return 'expired';
  const m = Math.round(minutes);
  const days = Math.floor(m / 1440);
  const hours = Math.floor((m % 1440) / 60);
  const mins = m % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

/** Minutes after midnight IST of an ISO instant. */
export function istMinutes(iso: string): number {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  }).formatToParts(new Date(iso));
  const hour = Number(parts.find((part) => part.type === 'hour')?.value ?? 0);
  const minute = Number(parts.find((part) => part.type === 'minute')?.value ?? 0);
  return (hour % 24) * 60 + minute;
}

/** 13:30 IST: after it, expiry-day gamma can squeeze. */
const SQUEEZE_FROM_MIN = 13 * 60 + 30;
/** Within this share of spot (0.3%) the pin is "close". */
const PIN_NEAR = 0.003;

export type ExpiryAlert = 'wallBroken' | 'pinRisk' | null;

export interface ExpiryRead {
  isExpiryDay: boolean;
  timeLeft: string;
  /** ATM gamma share now, 0-1. */
  concentration: number;
  /** Now over the session's first frame; `null` when the first was zero. */
  buildUp: number | null;
  alert: ExpiryAlert;
  afterSqueezeTime: boolean;
}

/**
 * The expiry-day read for one frame.
 *
 * After 13:30 IST on expiry day, ATM gamma is many times Monday's: a spot that
 * has crossed a wall can force writers to cover fast (a squeeze), and a spot
 * sitting next to the pin strike tends to be dragged back to it.
 */
export function expiryRead(view: GexView, index: number): ExpiryRead {
  const frame = view.frames[index];
  const first = view.frames[0];
  const concentration = frame?.atm_concentration ?? 0;
  const start = first?.atm_concentration ?? 0;
  const isExpiryDay =
    view.is_expiry_day === true ||
    (frame?.minutes_to_expiry !== null &&
      frame?.minutes_to_expiry !== undefined &&
      frame.minutes_to_expiry <= 375);
  const afterSqueezeTime = frame ? istMinutes(frame.t) >= SQUEEZE_FROM_MIN : false;

  let alert: ExpiryAlert = null;
  if (frame && isExpiryDay && afterSqueezeTime) {
    const broke =
      (frame.call_wall !== null && frame.spot > frame.call_wall) ||
      (frame.put_wall !== null && frame.spot < frame.put_wall);
    const pin = frame.pin_strike ?? null;
    if (broke) alert = 'wallBroken';
    else if (pin !== null && Math.abs(frame.spot - pin) <= frame.spot * PIN_NEAR) alert = 'pinRisk';
  }

  return {
    isExpiryDay,
    timeLeft: fmtMinutes(frame?.minutes_to_expiry),
    concentration,
    buildUp: start > 0 ? concentration / start : null,
    alert,
    afterSqueezeTime
  };
}

export interface ConfluenceRow {
  label: string;
  value: string;
  note: string;
  tone: 'up' | 'down' | 'neutral';
}

/** Facts that sit beside the regime: PCR, Max Pain, the pin. Not a score. */
export function confluenceRows(view: GexView, index: number): ConfluenceRow[] {
  const frame = view.frames[index];
  const first = view.frames[0];
  if (!frame) return [];
  const rows: ConfluenceRow[] = [];

  const read = regimeRead(frame);
  rows.push({
    label: 'Regime',
    value: REGIME_COPY[read.regime].title,
    note: REGIME_COPY[read.regime].tagline,
    tone: read.regime === 'positive' ? 'up' : read.regime === 'negative' ? 'down' : 'neutral'
  });

  if (frame.pcr !== null && frame.pcr !== undefined) {
    const startPcr = first?.pcr ?? null;
    const change = startPcr !== null && startPcr !== undefined ? frame.pcr - startPcr : null;
    rows.push({
      label: 'PCR (OI)',
      value: frame.pcr.toFixed(2),
      note:
        change === null
          ? 'put / call open interest'
          : `${change >= 0 ? '+' : ''}${change.toFixed(2)} since ${timeOfDay(first!.t)}: ${
              change > 0.02 ? 'more put writing' : change < -0.02 ? 'more call writing' : 'steady'
            }`,
      tone: frame.pcr >= 1 ? 'up' : 'down'
    });
  }

  const maxPain = frame.max_pain ?? null;
  if (maxPain !== null) {
    const gap = maxPain - frame.spot;
    rows.push({
      label: 'Max Pain',
      value: fmtStrike(maxPain),
      note: `${gap >= 0 ? '+' : ''}${Math.round(gap)} from spot: ${
        Math.abs(gap) < frame.spot * 0.002
          ? 'spot is at the magnet'
          : gap > 0
            ? 'pulls up'
            : 'pulls down'
      }`,
      tone: 'neutral'
    });
  }

  const pin = frame.pin_strike ?? null;
  if (pin !== null) {
    rows.push({
      label: 'Pin strike',
      value: fmtStrike(pin),
      note:
        maxPain !== null && Math.abs(pin - maxPain) <= Math.max(1, frame.spot * 0.002)
          ? 'agrees with Max Pain: a strong magnet'
          : `${pin - frame.spot >= 0 ? '+' : ''}${Math.round(pin - frame.spot)} from spot`,
      tone: 'neutral'
    });
  }

  const range = expectedRange(frame);
  if (range) {
    rows.push({
      label: 'Wall range',
      value: `${fmtStrike(range.low)} – ${fmtStrike(range.high)}`,
      note: `${Math.round(range.width)} pts wide; spot ${range.inside ? 'inside' : 'outside'}`,
      tone: range.inside ? 'neutral' : 'down'
    });
  }
  return rows;
}

/** `11:40` in IST. */
export function timeOfDay(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  }).format(new Date(iso));
}

/** "11:40 · spot crossed below the flip (24,032): regime turned negative". */
export function eventLabel(event: GexFlipEvent): string {
  const turned = event.after === 'below' ? 'negative (trending)' : 'positive (range)';
  return `Spot crossed ${event.after} the flip (${fmtStrike(Math.round(event.flip))}): regime turned ${turned}`;
}

/**
 * The visible window as a spreadsheet.
 *
 * Exports what is on screen, not the whole payload: the strike filter is a
 * deliberate choice about what is worth looking at, and an export that quietly
 * ignored it would not match the chart it was taken from.
 *
 * Pure — it returns the text, and the route owns the Blob. That keeps the
 * escaping testable without a DOM.
 */
export function gexCsv(bars: GexBar[], frame: GexFrame | undefined): string {
  const header = 'strike,call_gex_cr,put_gex_cr,net_gex_cr,abs_gex_cr';
  const rows = bars.map((bar) => [bar.strike, bar.callGex, bar.putGex, bar.net, bar.abs].join(','));
  // A bare table of numbers with no timestamp is unusable a day later, and the
  // scrubbed frame — not "now" — is what these rows describe.
  const stamp = frame ? `# as of ${frame.t}, spot ${frame.spot}` : '# no data';
  return [stamp, header, ...rows].join('\n');
}

/** `gex-NIFTY-2026-08-06-1540.csv` — sortable, and says which frame it is. */
export function csvFilename(symbol: string, frame: GexFrame | undefined): string {
  if (!frame) return `gex-${symbol}.csv`;
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Kolkata',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  }).formatToParts(new Date(frame.t));
  const at = (type: string) => parts.find((part) => part.type === type)?.value ?? '00';
  return `gex-${symbol}-${at('year')}-${at('month')}-${at('day')}-${at('hour')}${at('minute')}.csv`;
}
