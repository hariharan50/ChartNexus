/**
 * Every string and link on the marketing pages, in one place.
 *
 * One file so "does the product actually do this?" is a single review. Last
 * checked against the app on 2026-12-03: the terminal's routes, the instrument
 * catalog, the broker adapters, Trade Buddy and the AI Console.
 *
 * What these pages MUST NOT claim, because the app — or the regulator —
 * contradicts it:
 *
 * - Trade calls, buy/sell signals, targets or any recommendation. The AI
 *   Console appears here only as something that *explains* the market (Hella,
 *   the MME100 briefing). Its call-making agents (Market Analysis, STRYX,
 *   HUGIN) stay off this site while SEBI Research Analyst registration is an
 *   open question.
 * - Real-time or tick streaming. Pages refresh about every 15 seconds.
 * - Paid plans. There is no payment flow; the app says "Free plan".
 * - Order placement. ChartNexus is read-only by construction, and that is a
 *   selling point.
 * - Anything still labelled "coming soon" in the app (`LIVE_VS_SOON.soon`).
 */

import type { GlyphName } from './components/icons';

/** The marketing nav, one route per section. */
export const NAV: { label: string; to: string }[] = [
  { label: 'Home', to: '/' },
  { label: 'Features', to: '/features' },
  { label: 'Coverage', to: '/coverage' },
  { label: 'How it works', to: '/how-it-works' },
  { label: 'Scope', to: '/scope' }
];

/** "200+" rather than the exact count: the catalog (9 indices, ~218 F&O
 *  stocks) moves with every exchange revision, and this line should not. */
export const HERO_STATS = [
  { value: '200+', caption: 'F&O instruments' },
  { value: '15s', caption: 'refresh cycle' },
  { value: 'Free', caption: 'no card, no plan' }
];

/* ── Home · the four desks ───────────────────────────────────────────────────
   Each card links to its group on the Features page (`MODULE_GROUPS` ids). */
export const SUITE: { glyph: GlyphName; title: string; body: string; to: string }[] = [
  {
    glyph: 'layers',
    title: 'Options Lab',
    body: 'Option chain, OI build-up, PCR, max pain, gamma and vega, straddles and the volatility set — IV against HV, IV percentile, skew and term structure.',
    to: '/features#options-lab'
  },
  {
    glyph: 'trend',
    title: 'Future Lab',
    body: 'Futures price against open interest, market movers, a heatmap of the F&O board, FII/DII flows, advance-decline and sector rotation.',
    to: '/features#future-lab'
  },
  {
    glyph: 'bell',
    title: 'Trade Buddy',
    body: 'Mark your own levels in the morning and get alerts on approaches, touches, breaks and reclaims — on your own Telegram bot or WhatsApp.',
    to: '/features#trade-buddy'
  },
  {
    glyph: 'spark',
    title: 'AI Console',
    body: 'Ask Hella what the chain and price are doing, or read the MME100 pre-market brief. It explains the market; it never tells you what to trade.',
    to: '/features#ai-console'
  }
];

/* ── Home · bring your own broker ────────────────────────────────────────────
   Text only — no broker logos on the marketing site. */
export const BROKERS: { name: string; tag: string; points: string[] }[] = [
  {
    name: 'Zerodha Kite',
    tag: 'Preferred feed',
    points: [
      'Connect your own Kite Connect app — open interest arrives with every quote',
      'The session ends at 06:00 IST each day; sign in again each morning',
      'Market data only: no order, portfolio, margin or GTT access in the code'
    ]
  },
  {
    name: 'FYERS',
    tag: 'Also supported',
    points: [
      'Connect your own FYERS API app instead of, or as well as, Kite',
      'Request limits are enforced on our side, so a busy page falls back to recent data',
      'Market data only — the same read-only promise'
    ]
  }
];

/** Features page grid: one card per area, detail below in `MODULE_DETAILS`. */
export const FEATURES: { glyph: GlyphName; title: string; body: string }[] = [
  {
    glyph: 'layers',
    title: 'Option chain & open interest',
    body: 'The CE/PE ladder with LTP, OI and OI change, multi-strike OI and volume, and the day’s call and put OI written since the bell — for every F&O index and stock.'
  },
  {
    glyph: 'scale',
    title: 'PCR & max pain',
    body: 'Put-call ratio by open interest and by volume, the max-pain strike and the OI walls, with their history through the session for the indices.'
  },
  {
    glyph: 'activity',
    title: 'Gamma, vega & greeks',
    body: 'Per-strike dealer gamma in crore per 1% move, vega change since the open, and the option greeks charted through the session.'
  },
  {
    glyph: 'pulse',
    title: 'Volatility',
    body: 'Implied volatility against historical volatility, IV percentile, intraday IV, the volatility skew and the term structure across expiries.'
  },
  {
    glyph: 'trend',
    title: 'Future Lab',
    body: 'Futures price against OI with build-up labels, market movers, a heatmap and stock watch, plus FII/DII flows, breadth and sector rotation.'
  },
  {
    glyph: 'shield',
    title: 'Provenance on every number',
    body: 'Each figure declares whether it is live, cached, last-good or simulated — and how old it is. Degraded data is labelled, not hidden.'
  }
];

/** Coverage page: the live tools, one row each. */
export const COVERAGE = [
  'Option chain & open interest',
  'Multi OI & volume',
  'Put-call ratio & max pain',
  'Smart OI & price vs OI',
  'Gamma exposure & vega',
  'IV vs HV, IV percentile & intraday IV',
  'Volatility skew & term structure',
  'ATM straddle, multistrike & premium decay',
  'Option greeks, straddle chart & straddle P&L',
  'Futures dashboard, movers & heatmap',
  'FII/DII flows & market breadth',
  'Trade Buddy level alerts'
];

export const SCOPE = [
  {
    title: 'Instruments',
    body: 'Every F&O index and stock in the exchange catalog — 200+ contracts — with lot sizes read from your broker’s instrument list each morning.'
  },
  {
    title: 'Market data',
    body: 'Your own Zerodha Kite or FYERS connection. Until you connect one, every page runs on simulated data, labelled as such.'
  },
  {
    title: 'Read-only by design',
    body: 'ChartNexus never places an order, holds funds, or gives advice. It reads the market and works it out.'
  },
  {
    title: 'Provenance built in',
    body: 'Every response is tagged live, cached, last-good or simulated, with its age — so a stale number can never pass for a fresh one.'
  }
];

export const STEPS = [
  {
    n: '01',
    title: 'Create a free account',
    body: 'Register in a moment — no card, no broker connection, and no trial timer counting down.'
  },
  {
    n: '02',
    title: 'Read the desk',
    body: 'Pick an index or a stock and explore the Options Lab and Future Lab on simulated data, clearly labelled.'
  },
  {
    n: '03',
    title: 'Connect a broker when ready',
    body: 'Add your own Zerodha Kite or FYERS API app for live market data. With Kite, sign in once each morning — its session ends at 06:00 IST.'
  },
  {
    n: '04',
    title: 'Mark your levels',
    body: 'Optional: set the day’s levels in Trade Buddy, connect your Telegram bot or WhatsApp, and let the watcher alert you through the session.'
  }
];

export const FOOTER_COLS: { title: string; links: { label: string; to: string }[] }[] = [
  {
    title: 'Product',
    links: [
      { label: 'Features', to: '/features' },
      { label: 'Coverage', to: '/coverage' },
      { label: 'How it works', to: '/how-it-works' },
      { label: 'Scope', to: '/scope' }
    ]
  },
  {
    title: 'Company',
    links: [
      { label: 'Provenance', to: '/scope' },
      { label: 'Read-only policy', to: '/scope' }
    ]
  },
  {
    title: 'Get started',
    links: [
      { label: 'Create account', to: '/register' },
      { label: 'Sign in', to: '/login' }
    ]
  }
];

/* ── Features · module deep-dive ─────────────────────────────────────────────
   Grouped by desk. Each group renders under its own centred heading, and its
   `id` is the anchor the Home "four desks" cards link to. Every claim is
   something the terminal draws today. */
export type ModuleGroupId =
  'options-lab' | 'volatility' | 'future-lab' | 'trade-buddy' | 'ai-console';

export const MODULE_GROUPS: { id: ModuleGroupId; eyebrow: string; title: string; lead: string }[] =
  [
    {
      id: 'options-lab',
      eyebrow: 'Options Lab',
      title: 'Read the chain, and the positioning behind it.',
      lead: 'The live chain works for every F&O index and stock. The intraday history behind the series charts is captured for the indices.'
    },
    {
      id: 'volatility',
      eyebrow: 'Volatility & straddles',
      title: 'Price the premium, not just the direction.',
      lead: 'Where implied volatility sits against itself and against what the index has actually moved, and what the straddle has done through the day.'
    },
    {
      id: 'future-lab',
      eyebrow: 'Future Lab',
      title: 'Futures, flows and breadth in one place.',
      lead: 'The futures board with its build-up, the day’s movers, institutional flows and what is moving the index underneath.'
    },
    {
      id: 'trade-buddy',
      eyebrow: 'Trade Buddy',
      title: 'Your levels, watched for you.',
      lead: 'You decide the levels. The watcher follows the market through the session and tells you when price does something at one of them.'
    },
    {
      id: 'ai-console',
      eyebrow: 'AI Console',
      title: 'An analyst that explains — never recommends.',
      lead: 'Switch it on with your own Anthropic API key in Settings. It reads the terminal’s own data and explains it; it does not tell you what to buy or sell.'
    }
  ];

export const MODULE_DETAILS: {
  group: ModuleGroupId;
  glyph: GlyphName;
  title: string;
  body: string;
  points: string[];
}[] = [
  {
    group: 'options-lab',
    glyph: 'layers',
    title: 'Option chain',
    body: 'The CE/PE ladder around the at-the-money strike for every F&O index and stock, with the summary figures a desk reads first.',
    points: [
      'Last price, open interest and OI change per strike',
      'ATM, support and resistance strikes flagged on the ladder',
      'Spot, PCR, max pain and the ATM straddle summarised on top'
    ]
  },
  {
    group: 'options-lab',
    glyph: 'bars',
    title: 'Open interest & multi-OI',
    body: 'Where positions were added or unwound across strikes through the session, so build-up and unwinding read at a glance rather than as a wall of numbers.',
    points: [
      'Per-strike OI and change from the session open',
      'Multi-strike OI and volume compared side by side',
      'Smart OI: call and put OI written since the bell, and the spread between them'
    ]
  },
  {
    group: 'options-lab',
    glyph: 'scale',
    title: 'Put-call ratio & max pain',
    body: 'PCR by open interest and by volume, and the strike where the most option value would expire worthless — computed from the chain, not typed in.',
    points: [
      'PCR by OI and by volume, side by side',
      'Max-pain strike and the OI walls around it',
      'Both charted through the session for the indices'
    ]
  },
  {
    group: 'options-lab',
    glyph: 'activity',
    title: 'Gamma & vega exposure',
    body: 'Per-strike dealer gamma in crore per 1% move, and aggregate vega with its change since the open — so a move driven by volatility reads differently from one driven by direction.',
    points: [
      'Gamma per strike, and across the chain',
      'Aggregate vega and its change since the open',
      'Price against OI with the futures overlay'
    ]
  },
  {
    group: 'volatility',
    glyph: 'pulse',
    title: 'IV vs HV & IV percentile',
    body: 'Implied volatility set against historical volatility, and where today’s IV sits in its own range.',
    points: ['IV against HV over time', 'IV percentile (IVP)', 'Intraday IV through the session']
  },
  {
    group: 'volatility',
    glyph: 'activity',
    title: 'Skew & term structure',
    body: 'How implied volatility changes across strikes for one expiry, and across expiries for the at-the-money strike.',
    points: [
      'Volatility skew across strikes',
      'Term structure across expiries',
      'Both drawn from the live chain'
    ]
  },
  {
    group: 'volatility',
    glyph: 'clock',
    title: 'Straddles & premium decay',
    body: 'The rolling at-the-money straddle through the day, how premium has decayed, and the straddle at other strikes for comparison.',
    points: [
      'Rolling ATM straddle premium intraday',
      'Premium decay through the session',
      'Multistrike straddles, straddle chart and straddle P&L'
    ]
  },
  {
    group: 'volatility',
    glyph: 'scale',
    title: 'Option greeks',
    body: 'How one contract’s implied volatility and greeks moved through the session, rather than one number for right now.',
    points: [
      'IV, delta, theta, vega and gamma',
      'Both legs of the strike on one chart',
      'Today live, or an archived session'
    ]
  },
  {
    group: 'future-lab',
    glyph: 'trend',
    title: 'Futures dashboard & price vs OI',
    body: 'Every index and stock future with its price and open-interest change, labelled by what the pair means.',
    points: [
      'Long build-up, short build-up, short covering and long unwinding',
      'Futures price against OI through the day',
      'Stock watch for the contracts you follow'
    ]
  },
  {
    group: 'future-lab',
    glyph: 'bars',
    title: 'Market movers & heatmap',
    body: 'The day’s top gainers and losers across index and stock futures against the previous close, and the whole board as a heatmap.',
    points: [
      'Movers for indices and for stocks',
      'Heatmap of the F&O board',
      'Pick the contract with the expiry control'
    ]
  },
  {
    group: 'future-lab',
    glyph: 'database',
    title: 'FII/DII flows & breadth',
    body: 'What institutions did in cash and derivatives, and what is happening underneath the index.',
    points: [
      'FII/DII summary and cash flows',
      'Advance-decline through the session',
      'Index contributors, weightage and sector rotation'
    ]
  },
  {
    group: 'trade-buddy',
    glyph: 'bell',
    title: 'Level alerts',
    body: 'Mark the morning’s levels for an index. During market hours the watcher alerts on approaches, touches, confirmed breaks and reclaims.',
    points: [
      'Alerts on your own Telegram bot and on WhatsApp',
      'Your bot token and phone number are encrypted and shown masked',
      'Quick reset clears the levels and the day’s alerts'
    ]
  },
  {
    group: 'ai-console',
    glyph: 'chat',
    title: 'Hella, the analysis agent',
    body: 'Ask in plain language what the open interest, price action and levels are saying. Hella reads the same data as the terminal and shows its reasoning.',
    points: [
      'Questions about OI, levels, price action and risk',
      'Answers grounded in the terminal’s own data',
      'Educational — it does not recommend trades'
    ]
  },
  {
    group: 'ai-console',
    glyph: 'spark',
    title: 'MME100 pre-market brief',
    body: 'A briefing before the open: global cues, the day’s India setup, the sectors in focus and the risks.',
    points: [
      'Global cues and the India setup',
      'Sectors and risks in one read',
      'Printable briefing'
    ]
  }
];

/* ── Provenance legend ───────────────────────────────────────────────────────
   The four states every number can carry. This is the product's core promise,
   so the copy stays precise: what the state means and how fresh it is. */
export const PROVENANCE_LEGEND: {
  label: string;
  tone: 'live' | 'cached' | 'stale' | 'sim';
  meaning: string;
}[] = [
  {
    label: 'Live',
    tone: 'live',
    meaning: 'Fetched this cycle from your connected broker. The freshest a number gets.'
  },
  {
    label: 'Cached',
    tone: 'cached',
    meaning: 'Served from a recent capture to stay within rate limits, with its age shown.'
  },
  {
    label: 'Last-good',
    tone: 'stale',
    meaning:
      'The most recent value that succeeded, kept when a refresh fails rather than blanking out.'
  },
  {
    label: 'Simulated',
    tone: 'sim',
    meaning:
      'Mock market data — the default before you connect a broker. Clearly labelled, never disguised.'
  }
];

/* ── Coverage · instrument matrix ────────────────────────────────────────────
   The NSE and BSE option indices, and the stock row. FOCIT and NIFTYFPI are in
   the catalog but left out: Kite has no option chain for them, so under Kite
   they run on simulated data. Lot sizes are the exchange's current values (as
   read from the catalog on 2026-12-03);
   the terminal itself reads them from the broker each morning, so a revision
   reaches the app before it reaches this table. */
export const COVERAGE_MATRIX: {
  index: string;
  lot: string;
  expiry: string;
  source: string;
}[] = [
  { index: 'NIFTY', lot: '65', expiry: 'Weekly', source: 'Live chain + intraday history' },
  { index: 'BANKNIFTY', lot: '30', expiry: 'Monthly', source: 'Live chain + intraday history' },
  { index: 'SENSEX', lot: '20', expiry: 'Weekly', source: 'Live chain + intraday history' },
  { index: 'FINNIFTY', lot: '60', expiry: 'Monthly', source: 'Live chain + intraday history' },
  { index: 'MIDCPNIFTY', lot: '120', expiry: 'Monthly', source: 'Live chain + intraday history' },
  { index: 'NIFTYNXT50', lot: '25', expiry: 'Monthly', source: 'Live chain + intraday history' },
  { index: 'BANKEX', lot: '30', expiry: 'Monthly', source: 'Live chain + intraday history' },
  { index: 'F&O stocks', lot: 'Per contract', expiry: 'Monthly', source: 'Live chain' }
];

/* ── Coverage · live now vs. labelled coming-soon ────────────────────────────
   The honest split. `soon` items are placeholders inside the app, labelled
   "coming soon" there — they are NOT promised as available here. */
export const LIVE_VS_SOON: { live: string[]; soon: string[] } = {
  live: [
    'Options Lab — chain, OI, PCR, max pain, gamma, vega',
    'Volatility — IV vs HV, IVP, intraday IV, skew, term structure',
    'Straddles — ATM, multistrike, premium decay, chart and P&L',
    'Future Lab — dashboard, movers, heatmap, price vs OI',
    'FII/DII flows, advance-decline and sector rotation',
    'Trade Buddy level alerts on Telegram and WhatsApp',
    'AI Console — Hella and the MME100 brief'
  ],
  soon: [
    'Tick-by-tick streaming (pages refresh about every 15 seconds)',
    'Strategy chart and multi-straddle',
    'IV grid and OI crossover',
    'Option triggers and intraday booster',
    'Chart drawing tools',
    'Screeners'
  ]
};

/* ── How it works · what you need vs. what you don't ─────────────────────────*/
export const NEEDS: { need: string[]; skip: string[] } = {
  need: [
    'An email address',
    'A few minutes to look around',
    'Optionally, a Zerodha Kite or FYERS API app for live data',
    'Optionally, a Telegram bot or WhatsApp for Trade Buddy alerts'
  ],
  skip: [
    'A credit or debit card',
    'A funded broker account',
    'A trial timer counting down',
    'Any trading experience'
  ]
};

/* ── How it works · FAQ ──────────────────────────────────────────────────────
   Honest answers only. If the app polls every ~15s, the FAQ says so. */
export const FAQ: { q: string; a: string }[] = [
  {
    q: 'Is ChartNexus free?',
    a: 'Yes. There is no card, no paid plan and no trial timer. Create an account with an email and read the desk on simulated data straight away.'
  },
  {
    q: 'Do I need a broker account?',
    a: 'No. Every page works on simulated data, clearly labelled. For live market data, connect your own Zerodha Kite or FYERS API app in Settings.'
  },
  {
    q: 'Why do I sign in to Kite every morning?',
    a: 'Zerodha ends every Kite Connect session at 06:00 IST. That is Zerodha’s rule, not ours: reconnect once each morning and the day’s data flows again.'
  },
  {
    q: 'Is the data real-time?',
    a: 'No — pages refresh on a short cycle (about every 15 seconds); they do not stream tick by tick. Every number is stamped with its age so you always know how fresh it is.'
  },
  {
    q: 'Can it place trades for me?',
    a: 'Never. ChartNexus is read-only by construction: it cannot place an order, modify a position or hold funds — even with your broker connected.'
  },
  {
    q: 'Which instruments are covered?',
    a: 'Every F&O index and stock — 200+ contracts. The live chain, OI, PCR and max pain work for all of them; the intraday history behind the series charts is captured for the indices.'
  },
  {
    q: 'Does it send alerts?',
    a: 'Yes, through Trade Buddy. You mark your own levels, and the watcher alerts you on your own Telegram bot or WhatsApp when price approaches, touches, breaks or reclaims one.'
  },
  {
    q: 'Is there AI, and does it tell me what to trade?',
    a: 'The AI Console explains what the chain and price are doing, and writes a pre-market brief. It does not recommend trades. It runs on your own Anthropic API key, which you add in Settings.'
  },
  {
    q: 'What does “provenance” mean here?',
    a: 'Every figure declares whether it is live, cached, last-good or simulated, and how old it is. A stale number can never quietly pass for a fresh one.'
  },
  {
    q: 'Are my broker keys safe?',
    a: 'Your API secret and session token are encrypted at rest (AES-256-GCM), never shown back in full, and used only to read market data.'
  }
];

/* ── Scope · read-only guarantees ────────────────────────────────────────────*/
export const GUARANTEES: { glyph: GlyphName; title: string; body: string }[] = [
  {
    glyph: 'ban',
    title: 'Never places an order',
    body: 'No order entry, no modification, no cancellation. The broker code has no path to the order book — by design, not by policy.'
  },
  {
    glyph: 'wallet',
    title: 'Never holds funds',
    body: 'No wallet, no margin, no payments rail. There is nothing to deposit and nothing to withdraw.'
  },
  {
    glyph: 'chat',
    title: 'Never gives advice',
    body: 'ChartNexus shows what the market says. It does not tell you what to trade and gives no SEBI-regulated advice — the AI Console included.'
  },
  {
    glyph: 'shield',
    title: 'Provenance on every number',
    body: 'Live, cached, last-good or simulated — with its age. Degraded data is labelled, not hidden.'
  }
];

/* ── Home · teaser cards linking deeper ──────────────────────────────────────*/
export const HOME_HIGHLIGHTS: { glyph: GlyphName; title: string; body: string; to: string }[] = [
  {
    glyph: 'layers',
    title: 'Everything, already worked out',
    body: 'Every module, desk by desk — what it is, and what it actually puts on screen.',
    to: '/features'
  },
  {
    glyph: 'database',
    title: 'What you can read today',
    body: 'The instruments, the tools that work right now, and an honest line on what is still coming.',
    to: '/coverage'
  },
  {
    glyph: 'refresh',
    title: 'From stranger to the chain in four steps',
    body: 'Create a free account, read the desk, connect a broker and set your alerts — each only when you are ready.',
    to: '/how-it-works'
  }
];
