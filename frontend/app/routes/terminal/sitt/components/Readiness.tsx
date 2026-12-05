import type { SittFeed, SittModule, TickerChip } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import s from './Readiness.module.css';

interface Props {
  feeds: readonly SittFeed[];
  ticker: readonly TickerChip[];
  /** Built modules, from the snapshot. */
  modules: readonly SittModule[];
  ladderZones: number;
}

/** The modules SITT will run, in build order. `key` marks the ones already built. */
const MODULES: { name: string; phase: number; key?: string }[] = [
  { name: 'Macro Intelligence (MPI)', phase: 2, key: 'macro' },
  { name: 'Volatility Lab', phase: 2, key: 'volatility' },
  { name: 'CPR, pivots, PDH/PDL', phase: 2, key: 'structure' },
  { name: 'Level Ladder', phase: 2, key: 'ladder' },
  { name: 'Gamma Map', phase: 3, key: 'gamma' },
  { name: 'Gap Engine', phase: 4, key: 'gap' },
  { name: 'Global Pulse', phase: 4, key: 'global' },
  { name: 'Flow & Positioning', phase: 4, key: 'flow' },
  { name: 'Event Radar', phase: 4, key: 'events' },
  { name: 'Market profile (TPO)', phase: 5, key: 'profile' },
  { name: 'Day-Type Predictor', phase: 5, key: 'daytype' },
  { name: 'Master Bias', phase: 6, key: 'bias' }
];

/** Pre-market readiness: which inputs are fresh, and what is not built yet. */
export default function Readiness({ feeds, ticker, modules, ladderZones }: Props) {
  const fresh = ticker.filter((chip) => !chip.stale).length;
  const byKey = new Map(modules.map((module) => [module.module, module]));
  const state = (key: string | undefined): 'ok' | 'down' | 'pending' => {
    if (!key) return 'pending';
    if (key === 'ladder') return ladderZones > 0 ? 'ok' : 'down';
    if (key === 'profile') return byKey.get('structure')?.payload.profile ? 'ok' : 'down';
    const module = byKey.get(key);
    return module && !module.stale ? 'ok' : 'down';
  };
  return (
    <section className={s.card} aria-labelledby="sitt-readiness">
      <h2 id="sitt-readiness" className={s.heading}>
        Readiness
      </h2>
      <ul className={s.list}>
        <li className={s.item}>
          <span className={cx(s.mark, fresh > 0 ? s.ok : s.down)} aria-hidden="true" />
          Macro inputs
          <span className={s.meta}>
            {fresh}/{ticker.length} fresh
          </span>
        </li>
        {feeds.map((feed) => (
          <li key={feed.source} className={s.item}>
            <span className={cx(s.mark, s[feed.status])} aria-hidden="true" />
            Feed: {feed.source}
            <span className={s.meta}>{feed.detail || feed.status}</span>
          </li>
        ))}
        {MODULES.map((module) => {
          const status = state(module.key);
          return (
            <li key={module.name} className={cx(s.item, status === 'pending' && s.pending)}>
              <span
                className={cx(s.mark, status === 'pending' ? s.unknown : s[status])}
                aria-hidden="true"
              />
              {module.name}
              <span className={s.meta}>
                {status === 'ok' ? 'ready' : status === 'down' ? 'stale' : `Phase ${module.phase}`}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
