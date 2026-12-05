import { type ComponentType, useEffect, useState } from 'react';
import { useSittOverviewQuery, useSittSnapshotQuery } from '$contexts/sitt/queries';
import { cx } from '$shared/ui/cx';
import type { SittMode, SittModule } from '$contexts/sitt/types';
import LevelLadder from './components/LevelLadder';
import {
  DayTypeBody,
  EventsBody,
  FlowBody,
  GammaBody,
  GapBody,
  GlobalBody,
  ItemsBody,
  MacroBody
} from './components/ModuleBodies';
import ModuleCard from './components/ModuleCard';
import ModuleDetail from './components/ModuleDetail';
import MacroTicker from './components/MacroTicker';
import Readiness from './components/Readiness';
import SittHeader, { type Underlying } from './components/SittHeader';
import s from './route.module.css';
import type { Route } from './+types/route';

export const meta: Route.MetaFunction = () => [
  { title: 'SITT — Super Intelligence Trade Terminal · ChartNexus' }
];

const SECTIONS = [
  {
    title: 'Overnight & macro',
    cards: [
      { key: 'global', title: 'Global Pulse' },
      { key: 'macro', title: 'Macro Pressure (MPI)' },
      { key: 'gap', title: 'Gap Engine' }
    ]
  },
  {
    title: 'Options & volatility',
    cards: [
      { key: 'gamma', title: 'Gamma Map' },
      { key: 'volatility', title: 'Volatility Lab' }
    ]
  },
  {
    title: 'Price structure',
    cards: [
      { key: 'structure', title: 'Structure & Profile' },
      { key: 'daytype', title: 'Day-Type Predictor' }
    ]
  },
  {
    title: 'Flows & news',
    cards: [
      { key: 'flow', title: 'Flow & Positioning' },
      { key: 'events', title: 'Event Radar' }
    ]
  }
] as const;

const TITLES: Record<string, string> = Object.fromEntries([
  ['bias', 'Master Bias'],
  ...SECTIONS.flatMap((section) => section.cards.map((card) => [card.key, card.title]))
]);

const BODIES: Record<string, ComponentType<{ module: SittModule }>> = {
  global: GlobalBody,
  macro: MacroBody,
  gap: GapBody,
  gamma: GammaBody,
  daytype: DayTypeBody,
  flow: FlowBody,
  events: EventsBody
};

const MODE_KEYS: Record<string, SittMode> = { '1': 'pre_market', '2': 'live', '3': 'review' };
const INDEX_KEYS: Record<string, Underlying> = { n: 'NIFTY', s: 'SENSEX' };

function typingInField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName);
}

/**
 * SITT — Super Intelligence Trade Terminal (ADR 0003). Open to every signed-in user.
 *
 * One framed header (feed health, mode, index, countdown, the Master Bias bar
 * and the macro ticker); then the module cards in four labelled sections, with
 * the Level Ladder and the readiness checklist in a right column that stays in
 * view. The bias bar and each card open a detail window. The mode follows the
 * IST clock until you pick one; `1`/`2`/`3`, `N`/`S` switch by key, `Esc`
 * closes a window. Everything is shared; SITT keeps no per-user data and has
 * no AI features and no alerts.
 */
export default function SuperIntelligenceTradeTerminal() {
  const overviewQ = useSittOverviewQuery();
  const overview = overviewQ.data;

  const [pickedMode, setPickedMode] = useState<SittMode | null>(null);
  const [underlying, setUnderlying] = useState<Underlying>('NIFTY');
  const mode = pickedMode ?? overview?.mode ?? null;
  const snapshotQ = useSittSnapshotQuery(underlying);
  const snapshot = snapshotQ.data;
  const [openModule, setOpenModule] = useState<string | null>(null);
  const moduleOf = (key: string): SittModule | undefined =>
    snapshot?.modules.find((module) => module.module === key);
  const opened = openModule ? moduleOf(openModule) : undefined;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || typingInField(event.target)) return;
      const key = event.key.toLowerCase();
      const nextMode = MODE_KEYS[key];
      if (nextMode) setPickedMode(nextMode);
      const nextIndex = INDEX_KEYS[key];
      if (nextIndex) setUnderlying(nextIndex);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div className={s.page}>
      <section className={s.hero}>
        <SittHeader
          feeds={overview?.feeds ?? []}
          nextOpen={overview?.next_open ?? null}
          clockMode={overview?.mode ?? null}
          mode={mode}
          onMode={setPickedMode}
          underlying={underlying}
          onUnderlying={setUnderlying}
          session={snapshot?.trade_date ?? overview?.trade_date ?? null}
          bias={moduleOf('bias')}
          dayType={moduleOf('daytype')}
          onOpenBias={() => setOpenModule('bias')}
        />
        <MacroTicker chips={overview?.ticker ?? null} />
      </section>

      {overviewQ.isError ? (
        <div className={s.error} role="alert">
          <p>Couldn&apos;t load SITT.</p>
          <button type="button" onClick={() => void overviewQ.refetch()}>
            Retry
          </button>
        </div>
      ) : null}

      <div className={s.layout}>
        <div className={s.main}>
          {SECTIONS.map((section) => (
            <section key={section.title} className={s.section} aria-label={section.title}>
              <h2 className={s.sectionTitle}>{section.title}</h2>
              <div className={cx(s.cards, section.cards.length === 3 ? s.three : s.two)}>
                {section.cards.map((card) => {
                  const module = moduleOf(card.key);
                  const Body = BODIES[card.key] ?? ItemsBody;
                  return (
                    <ModuleCard
                      key={card.key}
                      title={card.title}
                      module={module}
                      onOpen={() => setOpenModule(card.key)}
                    >
                      {module ? <Body module={module} /> : null}
                    </ModuleCard>
                  );
                })}
              </div>
            </section>
          ))}

          {snapshotQ.isError ? (
            <div className={s.error} role="alert">
              <p>Couldn&apos;t load the modules.</p>
              <button type="button" onClick={() => void snapshotQ.refetch()}>
                Retry
              </button>
            </div>
          ) : null}
        </div>

        <aside className={s.side} aria-label="Levels and readiness">
          <LevelLadder
            zones={snapshot?.ladder ?? null}
            reference={snapshot?.reference ?? null}
            referenceDay={snapshot?.reference_day ?? null}
            session={snapshot?.trade_date ?? null}
          />
          {overview ? (
            <Readiness
              feeds={overview.feeds}
              ticker={overview.ticker}
              modules={snapshot?.modules ?? []}
              ladderZones={snapshot?.ladder.length ?? 0}
            />
          ) : null}
        </aside>
      </div>

      {opened ? (
        <ModuleDetail
          title={TITLES[opened.module] ?? opened.module}
          module={opened}
          onClose={() => setOpenModule(null)}
        />
      ) : null}

      <p className={s.footnote}>
        Changes are measured since the 15:30 IST India close. Green helps Indian equities, red hurts
        them, grey is stale and never scored. Decision support only: SITT never places, reads or
        tracks orders.
      </p>
    </div>
  );
}
