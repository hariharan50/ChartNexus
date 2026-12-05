import { QueryClientProvider } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState, type ComponentType } from 'react';
import { data, Link, Outlet, redirect, useLocation } from 'react-router';
import { currentUser } from '$contexts/identity/api';
import type { User } from '$contexts/identity/types';
import { useSignOut } from '$contexts/identity/use-session';
import { isApiError } from '$shared/api/errors';
import { createQueryClient } from '$shared/api/query-client';
import { createServerFetch } from '$shared/api/server-fetch';
import { RealtimeProvider } from '$shared/realtime/RealtimeProvider';
import { cx } from '$shared/ui/cx';
import IconBolt from '$shared/ui/icons/IconBolt';
import IconChart from '$shared/ui/icons/IconChart';
import IconChevronDown from '$shared/ui/icons/IconChevronDown';
import IconGlobe from '$shared/ui/icons/IconGlobe';
import IconGrid from '$shared/ui/icons/IconGrid';
import IconLayout from '$shared/ui/icons/IconLayout';
import IconMessage from '$shared/ui/icons/IconMessage';
import IconMoon from '$shared/ui/icons/IconMoon';
import IconSettings from '$shared/ui/icons/IconSettings';
import IconShield from '$shared/ui/icons/IconShield';
import IconSignOut from '$shared/ui/icons/IconSignOut';
import IconSun from '$shared/ui/icons/IconSun';
import IconTarget from '$shared/ui/icons/IconTarget';
import IconUser from '$shared/ui/icons/IconUser';
import { selectIsDark, useThemeStore } from '$shared/ui/theme-store';
import { useHydratePreferences } from '$shared/ui/use-hydrate-preferences';
import { requestIdContext } from '../../middleware/context';
import FutureLabPanel from './components/FutureLabPanel';
import SymbolSearch from './components/SymbolSearch';
import OptionsLabPanel from './components/OptionsLabPanel';
import s from './layout.module.css';
import type { Route } from './+types/layout';

/**
 * Gate for every terminal route — `(terminal)/+layout.ts`.
 *
 * This is a convenience redirect, not the security boundary — the API
 * authorises every request on its own. Its job is to send a signed-out visitor
 * to the sign-in page instead of showing them an empty shell full of 401s.
 */
/** The 503 body the root error page recognises. */
export const API_UNREACHABLE = 'api_unreachable';

export async function loader({ request, context }: Route.LoaderArgs) {
  // SvelteKit's load-scoped `fetch` forwarded cookies during SSR for free;
  // `createServerFetch` is what replaces that.
  const fetcher = createServerFetch(request, context.get(requestIdContext));

  try {
    return { user: await currentUser(fetcher) };
  } catch (error) {
    if (isApiError(error) && (error.status === 401 || error.status === 403)) {
      const url = new URL(request.url);
      throw redirect(`/login?next=${encodeURIComponent(url.pathname + url.search)}`, 303);
    }
    if (!isApiError(error) || error.status >= 502) {
      // No answer at all (fetch failed: the API is down or restarting) or a
      // gateway saying the same. Not a bug on this page, and not worth a
      // generic 500 — say what is actually wrong, as a 503 the error page
      // knows how to explain.
      throw data(API_UNREACHABLE, { status: 503, statusText: 'Service Unavailable' });
    }
    throw error;
  }
}

/**
 * SvelteKit's universal `+layout.ts` only re-ran on `invalidateAll()`. React
 * Router would otherwise re-fetch the profile on every client navigation within
 * the group, turning one `/auth/me` per document load into one per click.
 * Signing out revalidates explicitly instead.
 */
export function shouldRevalidate() {
  return false;
}

export default function TerminalLayout({ loaderData }: Route.ComponentProps) {
  // One client per browser session. Created here (not at module scope) so an
  // SSR render never shares cache across requests.
  const [queryClient] = useState(createQueryClient);

  // Adopt the persisted theme and display preferences once the browser is available.
  useHydratePreferences();

  return (
    <QueryClientProvider client={queryClient}>
      {/* Inside the query provider: the socket's only job is invalidating that
          cache. Outside the shell: one connection for the whole terminal, so a
          navigation does not drop and re-handshake it. */}
      <RealtimeProvider>
        {/* The shell is a child so its hooks sit inside the provider. */}
        <TerminalShell user={loaderData.user} />
      </RealtimeProvider>
    </QueryClientProvider>
  );
}

// The top-level menu.
//
// **Five entries, and it should stay five.** The header is one flex row, so
// every top-level item competes for width with the search box and the account
// cluster on the right. At eight items it needed 1574px and silently painted
// the last tab underneath the search field on any screen narrower than that —
// a 1536px laptop, which is to say most of them. A new destination belongs
// inside one of these menus, not beside them.
type NavChild = {
  label: string;
  href: string;
  icon?: ComponentType;
  desc?: string;
};
type NavItem = {
  label: string;
  href: string;
  children?: NavChild[];
  menuTitle?: string;
  menuSub?: string;
  mega?: boolean;
  futureMega?: boolean;
};

const nav: NavItem[] = [
  {
    label: 'Dashboards',
    href: '/dashboard',
    menuTitle: 'Dashboards',
    menuSub: 'Live market views & analytics',
    children: [
      {
        label: 'Dashboard',
        href: '/dashboard',
        icon: IconChart,
        desc: 'Live intelligence overview'
      },
      {
        label: 'Advance Dashboard',
        href: '/advanced-dashboard',
        icon: IconTarget,
        desc: 'Deeper multi-index analytics'
      },
      { label: 'Options', href: '/options', icon: IconChart, desc: 'Chain, PCR, max pain & OI' },
      {
        label: 'GIA — Global Index Analysis',
        href: '/global-index-analysis',
        icon: IconGlobe,
        desc: 'World benchmarks & the Indian open'
      },
      {
        label: 'SITT — Super Intelligence Trade Terminal',
        href: '/sitt',
        icon: IconBolt,
        desc: 'Pre-market, live & review terminal'
      }
    ]
  },
  { label: 'Options Lab', href: '/options/open-interest', mega: true },
  { label: 'Future Lab', href: '/future-lab', futureMega: true },
  {
    label: 'AI Console',
    href: '/ai-console',
    menuTitle: 'AI Console',
    menuSub: 'Signal analysis, HELLA, STRYX, HUGIN & MME100',
    children: [
      {
        label: 'Market Analysis',
        href: '/ai-console',
        icon: IconBolt,
        desc: 'Decision, skills, levels & trade scaffold'
      },
      {
        label: 'Hella Analysis Agent',
        href: '/ai-console/agent',
        icon: IconMessage,
        desc: 'Ask Hella about the call'
      },
      {
        label: 'STRYX — Trade Calls',
        href: '/ai-console/stryx',
        icon: IconTarget,
        desc: 'Aggressive setup hunter with a defined stop'
      },
      {
        label: 'HUGIN — Market Memory',
        href: '/ai-console/hugin',
        icon: IconChart,
        desc: 'Hourly reads, graded against what happened'
      },
      {
        label: 'MME100 — Market Analysis',
        href: '/ai-console/mme100',
        icon: IconChart,
        desc: 'Pre-market analysis with live global cues'
      }
    ]
  },
  {
    label: 'Tools',
    href: '/tools',
    menuTitle: 'Tools',
    menuSub: 'Charting workspace, desk utilities and the tool library',
    children: [
      {
        label: 'Chart Tools',
        href: '/analyse',
        icon: IconLayout,
        desc: 'Multi-chart workspace, one to four up'
      },
      {
        label: 'Advance Tools',
        href: '/advance-tool',
        icon: IconBolt,
        desc: 'Messaging channels and desk utilities'
      },
      {
        label: 'All Tools',
        href: '/tools',
        icon: IconGrid,
        desc: 'The full analytical tool library'
      }
    ]
  }
];

function TerminalShell({ user }: { user: User }) {
  const location = useLocation();
  const signOut = useSignOut();
  const isDark = useThemeStore(selectIsDark);
  const toggleTheme = useThemeStore((state) => state.toggle);

  const [signingOut, setSigningOut] = useState(false);

  const initials = (user.display_name || user.email || '?')
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part: string) => part[0]?.toUpperCase() ?? '')
    .join('');

  const shortName = (user.display_name || user.email || 'Account').split(/[\s@]/)[0];

  // Admin Page is shown only to admins. It opens the API monitor; the server
  // re-checks the admin role on every request, so hiding the link is a
  // convenience, not the protection.
  const isAdmin = user.roles.includes('admin');

  /** For the top-level tabs, where a section owns everything beneath it. */
  const isActive = (href: string): boolean =>
    location.pathname === href || location.pathname.startsWith(href + '/');

  /**
   * For the submenu entries, which are leaf destinations.
   *
   * A prefix match is wrong here: `/options/*` belongs to the Options Lab
   * mega-menu, not to the Dashboards → Options entry, so on
   * `/options/open-interest` both lit up at once. The Options Lab and Future Lab
   * panels have always matched exactly; this brings the one remaining submenu
   * into line.
   */
  const isCurrent = (href: string): boolean => location.pathname === href;

  /**
   * The two mega-menu tabs own their whole subtree outright. Keeping that in
   * one place lets the tab itself and the tabs it outranks read the same rule.
   */
  const inOptionsLab = location.pathname.startsWith('/options/');
  const inFutureLab = location.pathname.startsWith('/future-lab');
  const inMegaSection = inOptionsLab || inFutureLab;

  /**
   * For a top-level tab that owns a submenu.
   *
   * Its own `href` is not enough: Tools points at `/tools`, but Chart Tools and
   * Advance Tools live at `/analyse` and `/advance-tool`, so matching the
   * parent alone would leave the header with nothing lit on two of its three
   * destinations. Each of those used to be its own tab, which is exactly the
   * highlight this restores.
   *
   * The children still match by prefix — `/advance-tool/channels` has to light
   * Tools — so a mega section has to be excluded explicitly: Dashboards →
   * Options sits at `/options`, which prefix-matches every Options Lab page and
   * lit Dashboards alongside Options Lab on all of them.
   */
  const isSectionActive = (item: NavItem): boolean =>
    !inMegaSection &&
    (isActive(item.href) || (item.children?.some((child) => isActive(child.href)) ?? false));

  // Native <details> menus do not close one another or dismiss on an outside
  // click. We keep the whole header in `headerEl` and close every open menu on
  // an outside click, on Escape, and after any client-side navigation so only
  // one dropdown is ever visible at a time.
  const headerEl = useRef<HTMLElement>(null);

  const closeMenus = useCallback((except?: EventTarget | null) => {
    const root = headerEl.current;
    if (!root) return;
    for (const el of root.querySelectorAll<HTMLDetailsElement>('details[open]')) {
      if (except && el.contains(except as Node)) continue;
      el.open = false;
    }
  }, []);

  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      if (!headerEl.current?.contains(e.target as Node)) closeMenus();
      else closeMenus(e.target);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeMenus();
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [closeMenus]);

  // `afterNavigate(() => closeMenus())`.
  useEffect(() => {
    closeMenus();
  }, [location.pathname, closeMenus]);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await signOut();
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <div className={s.terminal}>
      <header className={s.nav} ref={headerEl}>
        <div className={s.navLeft}>
          {/* Labelled explicitly because below 72rem the wordmark is
              `display: none` and the bolt is decorative, which left the link
              with no accessible name at all on a phone. */}
          <Link className={s.brand} to="/dashboard" aria-label="ChartNexus">
            <span className={s.mark} aria-hidden="true">
              <IconBolt />
            </span>
            <span className={s.name}>ChartNexus</span>
          </Link>

          <nav className={s.primaryNav} aria-label="Primary">
            <ul>
              {nav.map((item) => (
                <li key={item.label}>
                  {item.mega ? (
                    <details className={s.navMenu}>
                      <summary className={cx(s.navLink, inOptionsLab && s.active)}>
                        {item.label}
                        <span className={s.caret} aria-hidden="true">
                          <IconChevronDown />
                        </span>
                      </summary>
                      <OptionsLabPanel />
                    </details>
                  ) : item.futureMega ? (
                    <details className={s.navMenu}>
                      <summary className={cx(s.navLink, inFutureLab && s.active)}>
                        {item.label}
                        <span className={s.caret} aria-hidden="true">
                          <IconChevronDown />
                        </span>
                      </summary>
                      <FutureLabPanel />
                    </details>
                  ) : item.children ? (
                    <details className={s.navMenu}>
                      <summary className={cx(s.navLink, isSectionActive(item) && s.active)}>
                        {item.label}
                        <span className={s.caret} aria-hidden="true">
                          <IconChevronDown />
                        </span>
                      </summary>
                      <div className={s.submenu}>
                        {item.menuTitle ? (
                          <div className={s.submenuHead}>
                            <p className={s.submenuTitle}>{item.menuTitle}</p>
                            {item.menuSub ? <p className={s.submenuSub}>{item.menuSub}</p> : null}
                          </div>
                        ) : null}
                        {item.children.map((child) => {
                          const Icon = child.icon;
                          return (
                            <Link
                              key={child.href}
                              className={cx(s.submenuItem, isCurrent(child.href) && s.active)}
                              to={child.href}
                              prefetch="intent"
                            >
                              {Icon ? (
                                <span className={s.submenuIco} aria-hidden="true">
                                  <Icon />
                                </span>
                              ) : null}
                              <span className={s.submenuText}>
                                <span className={s.submenuLabel}>{child.label}</span>
                                {child.desc ? (
                                  <span className={s.submenuDesc}>{child.desc}</span>
                                ) : null}
                              </span>
                            </Link>
                          );
                        })}
                      </div>
                    </details>
                  ) : (
                    <Link
                      className={cx(s.navLink, isActive(item.href) && s.active)}
                      to={item.href}
                      prefetch="intent"
                    >
                      {item.label}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <div className={s.navRight}>
          <SymbolSearch />

          <button
            type="button"
            className={s.iconBtn}
            onClick={() => toggleTheme()}
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title="Toggle theme"
          >
            {isDark ? <IconMoon /> : <IconSun />}
          </button>

          <details className={s.account}>
            <summary aria-label="Account menu">
              <span className={s.avatar} aria-hidden="true">
                {initials}
              </span>
              <span className={s.who}>{shortName}</span>
              <span className={s.caret} aria-hidden="true">
                <IconChevronDown />
              </span>
            </summary>
            <div className={s.menu}>
              <div className={s.menuHead}>
                <span className={s.menuAvatar} aria-hidden="true">
                  {initials}
                </span>
                <div className={s.menuIdentity}>
                  <p className={s.menuName}>{user.display_name}</p>
                  <p className={s.menuEmail}>{user.email}</p>
                  <span className={s.plan}>Free plan</span>
                </div>
              </div>

              <div className={s.menuList}>
                <Link className={s.menuItem} to="/settings/profile">
                  <span className={s.menuIco} aria-hidden="true">
                    <IconUser />
                  </span>
                  Profile
                </Link>
                {isAdmin ? (
                  <Link className={s.menuItem} to="/admin/api-monitor">
                    <span className={s.menuIco} aria-hidden="true">
                      <IconShield />
                    </span>
                    Admin Page
                  </Link>
                ) : null}
                <Link className={s.menuItem} to="/settings/global">
                  <span className={s.menuIco} aria-hidden="true">
                    <IconSettings />
                  </span>
                  Settings
                </Link>
              </div>

              <div className={s.menuDivider} role="separator" />

              <button
                className={cx(s.menuItem, s.danger)}
                type="button"
                onClick={handleSignOut}
                disabled={signingOut}
              >
                <span className={s.menuIco} aria-hidden="true">
                  <IconSignOut />
                </span>
                {signingOut ? 'Signing out…' : 'Sign out'}
              </button>
            </div>
          </details>
        </div>
      </header>

      {/* A <div>, not a <main>: root.tsx owns the page's one main landmark.

          Re-keyed on the pathname so the enter animation replays per route —
          the same device the landing and auth layouts use. The class goes on
          this existing element rather than a wrapper of its own: pages below
          resolve their height against it, and an extra `height: auto` div in
          between is what collapsed the charts to 0px once already. */}
      <div key={location.pathname} className={cx(s.content, s.pageEnter)}>
        <Outlet />
      </div>
    </div>
  );
}
