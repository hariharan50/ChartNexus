import type { ReactNode } from 'react';
import { dayTypeSplit, formatChange, safeLink, type DayTypeLabel } from '$contexts/sitt/format';
import type { ChipUnit, SittModule } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import GexProfile, { type StrikeExposure } from './GexProfile';
import s from './ModuleBodies.module.css';

type Row = Record<string, unknown>;

const num = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null;
const text = (value: unknown): string =>
  value === null || value === undefined ? '—' : String(value);

interface Regime {
  name: string;
  label: string;
  tone: string;
}

const signed = (value: number, digits = 0): string =>
  `${value > 0 ? '+' : ''}${value.toFixed(digits)}`;

const toneOf = (value: number | null): string | undefined =>
  value !== null && value > 0 ? s.bullish : value !== null && value < 0 ? s.bearish : undefined;

function Gauge({ score, label }: { score: number; label: string }) {
  return (
    <div className={s.gauge} role="img" aria-label={`${label} ${score.toFixed(0)} of ±100`}>
      <span className={s.mid} />
      <span className={s.marker} style={{ left: `${(score + 100) / 2}%` }} />
    </div>
  );
}

/** Label on the left (with an optional note under it), value on the right. */
function KeyValues({ rows }: { rows: Row[] }) {
  if (!rows.length) return null;
  return (
    <dl className={s.table}>
      {rows.map((item) => (
        <div key={text(item.name)} className={s.tr}>
          <dt className={s.key}>
            {text(item.name)}
            {item.note ? <span className={s.keyNote}>{text(item.note)}</span> : null}
          </dt>
          <dd className={s.value}>{text(item.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A three-column table with headings: name, move, score. The move and the
 * score are green when they help Indian equities, red when they hurt. */
function MoveTable({
  heads,
  rows
}: {
  heads: [string, string, string];
  rows: {
    key: string;
    name: string;
    move: string;
    score: string;
    tone: number | null;
    muted: boolean;
  }[];
}) {
  return (
    <table className={s.grid}>
      <thead>
        <tr>
          {heads.map((head, i) => (
            <th key={head} className={i ? s.num : undefined} scope="col">
              {head}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key} className={cx(row.muted && s.muted)}>
            <td>{row.name}</td>
            <td className={cx(s.num, !row.muted && toneOf(row.tone))}>{row.move}</td>
            <td className={cx(s.num, s.strong, !row.muted && toneOf(row.tone))}>{row.score}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Tags({ children }: { children: ReactNode }) {
  return <div className={s.tags}>{children}</div>;
}

/** The MPI: a −100..+100 gauge, each input's contribution, and the regimes. */
export function MacroBody({ module }: { module: SittModule }) {
  const regimes = (module.payload.regimes as Regime[] | undefined) ?? [];
  const fii = module.payload.fii as { label?: string } | undefined;
  const weights = module.payload.weights as { driver?: string | null; kind?: string } | undefined;
  return (
    <>
      <Gauge score={module.score ?? 0} label="MPI" />
      <MoveTable
        heads={['Input', 'Move', 'Impact']}
        rows={module.items.map((item: Row) => {
          const contribution = num(item.contribution);
          return {
            key: text(item.key),
            name: text(item.label),
            move: formatChange(num(item.change), (item.unit as ChipUnit) ?? 'pct'),
            score:
              item.stale === true ? 'stale' : contribution === null ? '—' : signed(contribution, 2),
            tone: contribution,
            muted: item.stale === true
          };
        })}
      />
      <Tags>
        {regimes
          .filter((regime) => regime.label !== 'UNKNOWN')
          .map((regime) => (
            <span key={regime.name} className={cx(s.tag, s[regime.tone])}>
              {regime.label.replaceAll('_', ' ')}
            </span>
          ))}
        {fii?.label && fii.label !== 'UNKNOWN' ? (
          <span className={s.tag}>{fii.label.replaceAll('_', ' ')}</span>
        ) : null}
      </Tags>
      <p className={s.note}>
        Weights: {weights?.kind ?? 'base'}
        {weights?.driver ? ` · driver of the week: ${weights.driver}` : ''}
      </p>
    </>
  );
}

const REGIME_TONE: Record<string, string> = {
  LONG_GAMMA: 'bullish',
  SHORT_GAMMA: 'bearish',
  AT_FLIP: 'mixed'
};

/** Gamma Map: regime tags, the GEX profile, then the key numbers. */
export function GammaBody({ module }: { module: SittModule }) {
  const regime = text(module.payload.regime);
  const pin = module.payload.pin as { distance_pct?: number } | null | undefined;
  const items = module.items as Row[];
  const spot = num(items.find((item) => item.name === 'Spot')?.value);
  const flip = num(items.find((item) => item.name === 'Gamma flip')?.value);
  return (
    <>
      <Tags>
        <span className={cx(s.tag, s[REGIME_TONE[regime] ?? ''])}>
          {regime.replaceAll('_', ' ')}
        </span>
        {module.payload.expiry_day === true ? <span className={s.tag}>EXPIRY DAY</span> : null}
        {pin?.distance_pct !== undefined ? (
          <span className={s.tag}>pin {pin.distance_pct.toFixed(2)}% from max pain</span>
        ) : null}
      </Tags>
      <GexProfile
        profile={(module.payload.profile as StrikeExposure[] | undefined) ?? []}
        spot={spot}
        flip={flip}
      />
      <KeyValues rows={items.filter((item) => item.name !== 'Regime')} />
    </>
  );
}

/** Generic "name: value (note)" rows, as the volatility and structure engines send. */
export function ItemsBody({ module }: { module: SittModule }) {
  return <KeyValues rows={module.items as Row[]} />;
}

/** Global Pulse: risk gauge, then each group's move since India's close. */
export function GlobalBody({ module }: { module: SittModule }) {
  return (
    <>
      <Gauge score={module.score ?? 0} label="Global risk" />
      <MoveTable
        heads={['Market', 'Move', 'Score']}
        rows={module.items.map((item: Row) => {
          const score = num(item.score);
          const value = num(item.value);
          return {
            key: text(item.name),
            name: text(item.name),
            move:
              value === null
                ? 'stale'
                : item.name === 'US VIX'
                  ? value.toFixed(2)
                  : formatChange(value, 'pct'),
            score: score === null ? '—' : signed(score),
            tone: score,
            muted: value === null
          };
        })}
      />
    </>
  );
}

interface Odds {
  bucket?: string;
  direction?: string;
  samples?: number;
  filled_by_close?: number | null;
  continuation?: number | null;
  filled_by_1030?: number | null;
  samples_1030?: number;
}

const pct = (value: number | null | undefined): string =>
  value === null || value === undefined ? '—' : `${Math.round(value * 100)}%`;

/** Gap Engine: expected-gap gauge, the estimates, and the bucket's history. */
export function GapBody({ module }: { module: SittModule }) {
  const odds = module.payload.odds as Odds | undefined;
  const notes = (module.payload.notes as string[] | undefined) ?? [];
  return (
    <>
      <Gauge score={module.score ?? 0} label="Expected gap" />
      <KeyValues
        rows={(module.items as Row[]).filter((item) => !String(item.name).startsWith('History'))}
      />
      {odds && odds.samples ? (
        <div className={s.callout}>
          <span className={s.calloutTitle}>
            Past {odds.bucket} {odds.direction} gaps · {odds.samples} sessions
          </span>
          <span>
            Filled by close {pct(odds.filled_by_close)} · continued {pct(odds.continuation)}
            {odds.samples_1030
              ? ` · filled by 10:30 ${pct(odds.filled_by_1030)} (${odds.samples_1030})`
              : ''}
          </span>
        </div>
      ) : null}
      {notes.map((note) => (
        <p key={note} className={s.note}>
          {note}
        </p>
      ))}
    </>
  );
}

/** Flow & Positioning: score gauge, the flow rows, contrarian warnings. */
export function FlowBody({ module }: { module: SittModule }) {
  return (
    <>
      <Gauge score={module.score ?? 0} label="Flow score" />
      <KeyValues rows={module.items as Row[]} />
      {module.alerts.map((alert) => (
        <div key={alert.message} className={cx(s.callout, s.warn)}>
          {alert.message}
        </div>
      ))}
    </>
  );
}

interface NewsItem {
  title: string;
  link: string;
  source: string;
  impact: number | null;
  direction: number | null;
  scorer: string | null;
}

const RISK_TONE: Record<string, string> = { HIGH: 'bearish', MED: 'mixed', LOW: 'bullish' };

/** Event Radar: risk level, the session's events, the top headlines. */
export function EventsBody({ module }: { module: SittModule }) {
  const risk = text(module.payload.risk);
  const news = (module.payload.headlines as NewsItem[] | undefined) ?? [];
  const bias = num(module.payload.headline_bias);
  const events = module.items.filter((item: Row) => !String(item.name).startsWith('News'));
  return (
    <>
      <Tags>
        <span className={cx(s.tag, s[RISK_TONE[risk] ?? ''])}>Event risk {risk}</span>
        {bias !== null ? <span className={s.tag}>Headline bias {signed(bias, 1)}</span> : null}
        {module.payload.calendar_ok === false ? (
          <span className={s.tag}>Calendar stale</span>
        ) : null}
      </Tags>
      <KeyValues rows={events} />
      {news.length ? (
        <>
          <h4 className={s.subhead}>Top headlines</h4>
          <ul className={s.news}>
            {news.map((item) => {
              const href = safeLink(item.link);
              const direction = item.direction ?? 0;
              return (
                <li key={item.title} className={s.newsItem}>
                  {href ? (
                    <a
                      className={cx(s.newsTitle, s.newsLink)}
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      title={item.title}
                    >
                      {item.title}
                    </a>
                  ) : (
                    <span className={s.newsTitle}>{item.title}</span>
                  )}
                  <span className={s.newsMeta}>
                    {item.source} ·{' '}
                    <span className={cx(direction > 0 && s.bullish, direction < 0 && s.bearish)}>
                      impact {item.impact ?? '—'}/3
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      ) : null}
    </>
  );
}

const DAY_TONE: Record<DayTypeLabel, string> = {
  trend: 'trend',
  range: 'range',
  trap: 'trap',
  other: 'other'
};
const DAY_ROWS = new Set(['Trend', 'Range', 'Trap', 'Other']);

/** Day-Type Predictor: a split bar of trend / range / trap / other among matched
 * past sessions, then the gap-fill, up-close and range odds. */
export function DayTypeBody({ module }: { module: SittModule }) {
  const split = dayTypeSplit(
    module.payload.probabilities as Partial<Record<DayTypeLabel, number>> | undefined
  );
  return (
    <>
      <div
        className={s.split}
        role="img"
        aria-label={split.map((part) => `${part.label} ${part.percent}%`).join(', ')}
      >
        {split.map((part) => (
          <span
            key={part.label}
            className={cx(s.part, s[DAY_TONE[part.label]])}
            style={{ width: `${part.percent}%` }}
            title={`${part.label} ${part.percent}%`}
          >
            {part.percent >= 12 ? `${part.label} ${part.percent}%` : ''}
          </span>
        ))}
      </div>
      <KeyValues rows={module.items.filter((item: Row) => !DAY_ROWS.has(text(item.name)))} />
    </>
  );
}
