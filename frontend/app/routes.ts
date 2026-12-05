import { type RouteConfig, index, layout, prefix, route } from '@react-router/dev/routes';

/**
 * The route tree, declared explicitly rather than by file convention.
 *
 * SvelteKit route groups — `(public)`, `(terminal)` — have no filename
 * equivalent in React Router's flat-file convention, and an explicit config is
 * the only form that can be read side by side with the old `src/routes` tree.
 *
 * Mapping rules:
 *   `(group)/+layout.svelte`      → layout(file, children)          [pathless]
 *   `dir/+layout.svelte` + pages  → route('dir', file, [index(…)])  [pathful]
 *
 * Deliberately absent: every directory under `src/routes` that holds only a
 * `.gitkeep` and no `+page.svelte` — the whole `(admin)` group, plus
 * `(public)/disclosures`, `(terminal)/{copilot,futures,institutional,signals}`
 * and `settings/{api-keys,billing,organization,preferences}`. They are not
 * routes today and must not become routes here.
 */
export default [
  // `/` is the marketing landing page. It was a bare redirect to `/dashboard`
  // during the migration, when the app had no marketing homepage; its loader
  // now keeps that redirect for signed-in visitors only.
  // The marketing site: one page per section, sharing nav/CTA/footer chrome.
  layout('routes/landing/layout.tsx', [
    index('routes/landing/home.tsx'),
    route('features', 'routes/landing/features.tsx'),
    route('coverage', 'routes/landing/coverage.tsx'),
    route('how-it-works', 'routes/landing/how-it-works.tsx'),
    route('scope', 'routes/landing/scope.tsx')
  ]),
  route('healthz', 'routes/healthz.ts'),

  // ── (public) ──────────────────────────────────────────────────────────────
  layout('routes/public/layout.tsx', [
    route('login', 'routes/public/login.tsx'),
    route('register', 'routes/public/register.tsx'),
    route('forgot-password', 'routes/public/forgot-password.tsx')
  ]),

  // Ungrouped in SvelteKit too: the OAuth landing page renders its own chrome.
  route('auth/google/callback', 'routes/auth/google-callback.tsx'),

  // ── (terminal) ────────────────────────────────────────────────────────────
  layout('routes/terminal/layout.tsx', [
    route('dashboard', 'routes/terminal/dashboard/route.tsx'),
    route('advanced-dashboard', 'routes/terminal/advanced-dashboard/route.tsx'),
    route('global-index-analysis', 'routes/terminal/global-index-analysis/route.tsx'),
    route('sitt', 'routes/terminal/sitt/route.tsx'),
    route('option-chain', 'routes/terminal/option-chain/route.tsx'),
    route('analyse', 'routes/terminal/analyse/route.tsx'),

    // Tools — a card grid of the advanced graphical tools. Each box opens its
    // own page; `:tool` serves the slots that are not built yet, and a tool
    // gets a static route of its own as it lands (static wins over the param).
    ...prefix('tools', [
      index('routes/terminal/tools/route.tsx'),
      route('option-greeks', 'routes/terminal/tools/option-greeks/route.tsx'),
      route('straddle-chart', 'routes/terminal/tools/straddle-chart/route.tsx'),
      route('straddle-pnl', 'routes/terminal/tools/straddle-pnl/route.tsx'),
      route('trade-buddy', 'routes/terminal/tools/trade-buddy/route.tsx'),
      route(':tool', 'routes/terminal/tools/tool.tsx')
    ]),

    // Admin — platform pages. The API refuses non-admins on every request; the
    // header link is only shown to admins as a convenience.
    ...prefix('admin', [route('api-monitor', 'routes/terminal/admin/api-monitor/route.tsx')]),

    // Advance Tools — a main-nav home for power tools, each on its own page.
    ...prefix('advance-tool', [
      index('routes/terminal/advance-tool/route.tsx'),
      route('channels', 'routes/terminal/advance-tool/channels.tsx')
    ]),

    // The AI Console is two pages: the guidance read-out and the Hella chat.
    // `/ai-console` keeps resolving to the analysis page it always was.
    ...prefix('ai-console', [
      index('routes/terminal/ai-console/analysis/route.tsx'),
      route('agent', 'routes/terminal/ai-console/agent/route.tsx'),
      route('stryx', 'routes/terminal/ai-console/stryx/route.tsx'),
      route('hugin', 'routes/terminal/ai-console/hugin/route.tsx'),
      route('mme100', 'routes/terminal/ai-console/mme100/route.tsx')
    ]),

    ...prefix('options', [
      index('routes/terminal/options/index.tsx'),
      route('open-interest', 'routes/terminal/options/open-interest/route.tsx'),
      route('atm-straddle', 'routes/terminal/options/atm-straddle/route.tsx'),
      route('gamma-exposure', 'routes/terminal/options/gamma-exposure/route.tsx'),
      route('intraday-booster', 'routes/terminal/options/intraday-booster.tsx'),
      route('iv-grid', 'routes/terminal/options/iv-grid.tsx'),
      route('iv-hv', 'routes/terminal/options/iv-hv/route.tsx'),
      route('iv-hv-ivp', 'routes/terminal/options/iv-hv-ivp/route.tsx'),
      route('iv-intraday', 'routes/terminal/options/iv-intraday/route.tsx'),
      route('max-pain', 'routes/terminal/options/max-pain/route.tsx'),
      route('multi-oi-volume', 'routes/terminal/options/multi-oi-volume/route.tsx'),
      route('multi-straddle', 'routes/terminal/options/multi-straddle.tsx'),
      route('multistrike', 'routes/terminal/options/multistrike/route.tsx'),
      route('oi-crossover', 'routes/terminal/options/oi-crossover.tsx'),
      route('option-triggers', 'routes/terminal/options/option-triggers.tsx'),
      route('pcr', 'routes/terminal/options/pcr/route.tsx'),
      // Removed modules. Kept as redirects so open tabs and bookmarks land
      // in the Lab instead of the root error page.
      route('pe-ce-difference', 'routes/terminal/options/retired.tsx', {
        id: 'options-retired-pe-ce-difference'
      }),
      route('premium-decay', 'routes/terminal/options/premium-decay/route.tsx'),
      route('price-vs-oi', 'routes/terminal/options/price-vs-oi/route.tsx'),
      route('smart-oi', 'routes/terminal/options/smart-oi/route.tsx'),
      route('strategy-chart', 'routes/terminal/options/strategy-chart.tsx'),
      route('timeseries', 'routes/terminal/options/retired.tsx', {
        id: 'options-retired-timeseries'
      }),
      route('vega-analysis', 'routes/terminal/options/vega-analysis/route.tsx'),
      route('volatility-skew', 'routes/terminal/options/volatility-skew/route.tsx')
    ]),

    ...prefix('future-lab', [
      index('routes/terminal/future-lab/index.tsx'),
      route('dashboard', 'routes/terminal/future-lab/dashboard.tsx'),
      route('stocks', 'routes/terminal/future-lab/stocks.tsx'),
      route('heatmap', 'routes/terminal/future-lab/heatmap.tsx'),
      route('market-movers', 'routes/terminal/future-lab/market-movers.tsx'),
      route('price-vs-oi', 'routes/terminal/future-lab/price-vs-oi.tsx'),
      route('stock-watch', 'routes/terminal/future-lab/stock-watch/route.tsx'),

      // Analysis — institutional flow and index internals. Flat under
      // /future-lab rather than nested under /future-lab/analysis: the nav
      // groups them, but each is a destination in its own right and a deeper
      // URL would buy nothing.
      route('fii-dii-summary', 'routes/terminal/future-lab/analysis/fii-dii-summary.tsx'),
      route('fii-dii-cash', 'routes/terminal/future-lab/analysis/fii-dii-cash.tsx'),
      route('index-contributors', 'routes/terminal/future-lab/analysis/index-contributors.tsx'),
      route('advance-decline', 'routes/terminal/future-lab/analysis/advance-decline.tsx'),
      route('index-weightage', 'routes/terminal/future-lab/analysis/index-weightage.tsx'),
      route('sector-rotation', 'routes/terminal/future-lab/analysis/sector-rotation.tsx')
    ]),

    // settings/+layout.svelte is a *pathful* layout: it owns the /settings
    // segment as well as the nav chrome.
    route('settings', 'routes/terminal/settings/layout.tsx', [
      index('routes/terminal/settings/plans.tsx'),
      route('profile', 'routes/terminal/settings/profile.tsx'),
      route('security', 'routes/terminal/settings/security.tsx'),
      route('notifications', 'routes/terminal/settings/notifications.tsx'),
      route('layout', 'routes/terminal/settings/appearance.tsx'),
      route('global', 'routes/terminal/settings/global.tsx'),
      route('help', 'routes/terminal/settings/help.tsx'),
      route('broker', 'routes/terminal/settings/broker/route.tsx'),
      route('broker/callback', 'routes/terminal/settings/broker/callback.tsx'),
      // Zerodha returns here (CN_KITE_REDIRECT_URI; registered on the Kite app).
      route('broker/kite/callback', 'routes/terminal/settings/broker/kite-callback.tsx'),
      route('ai', 'routes/terminal/settings/ai/route.tsx'),
      route('power-agents', 'routes/terminal/settings/power-agents/route.tsx'),
      route('channels', 'routes/terminal/settings/channels/route.tsx')
    ])
  ])
] satisfies RouteConfig;
