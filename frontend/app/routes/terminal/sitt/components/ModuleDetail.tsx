import { formatIstTime, formatPrice } from '$contexts/sitt/format';
import type { SittModule } from '$contexts/sitt/types';
import InfoWindow, { type InfoTab } from '$shared/ui/InfoWindow';
import { cx } from '$shared/ui/cx';
import s from './ModuleDetail.module.css';

interface Props {
  title: string;
  module: SittModule;
  onClose: () => void;
}

type Row = Record<string, unknown>;

const cell = (value: unknown): string => {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : value.toFixed(3);
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  return String(value);
};

/** Every key that appears in any row, in first-seen order. */
function columns(rows: Row[]): string[] {
  const seen: string[] = [];
  for (const row of rows)
    for (const key of Object.keys(row)) if (!seen.includes(key)) seen.push(key);
  return seen.filter((key) => key !== 'data_ts');
}

/** The drawer behind a card: raw numbers, context, levels and how it is computed. */
export default function ModuleDetail({ title, module, onClose }: Props) {
  const payload = module.payload;
  const cols = columns(module.items);
  const regimes = (payload.regimes as Row[] | undefined) ?? [];
  const sectors = (payload.sectors as Row[] | undefined) ?? [];
  const pending = (payload.pending as string[] | undefined) ?? [];
  const unavailable = (payload.unavailable as string[] | undefined) ?? [];

  const tabs: InfoTab[] = [
    {
      id: 'numbers',
      label: 'Numbers',
      content: (
        <div className={s.scroll}>
          <table className={s.table}>
            <thead>
              <tr>
                {cols.map((col) => (
                  <th key={col}>{col.replaceAll('_', ' ')}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {module.items.map((row, index) => (
                <tr key={index}>
                  {cols.map((col) => (
                    <td key={col}>{cell(row[col])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    }
  ];

  if (regimes.length || sectors.length || module.alerts.length || payload.fii) {
    tabs.push({
      id: 'context',
      label: 'Context',
      content: (
        <div className={s.stack}>
          {module.alerts.length ? (
            <ul className={s.list}>
              {module.alerts.map((alert) => (
                <li key={alert.code} className={cx(s.alert, s[alert.severity])}>
                  <strong>{alert.code.replaceAll('_', ' ')}</strong> — {alert.message}
                </li>
              ))}
            </ul>
          ) : null}
          {regimes.length ? (
            <ul className={s.list}>
              {regimes.map((regime) => (
                <li key={cell(regime.name)}>
                  <strong>{cell(regime.label).replaceAll('_', ' ')}</strong>{' '}
                  <span className={s.muted}>
                    ({cell(regime.name).replaceAll('_', ' ')}, x{cell(regime.multiplier)})
                  </span>{' '}
                  — {cell(regime.reason)}
                </li>
              ))}
            </ul>
          ) : null}
          {sectors.length ? (
            <ul className={s.list}>
              {sectors.map((sector) => (
                <li key={cell(sector.move)}>
                  <strong>{cell(sector.move)}</strong>: helps{' '}
                  {(sector.helps as string[]).join(', ') || '—'}; hurts{' '}
                  {(sector.hurts as string[]).join(', ') || '—'}
                </li>
              ))}
            </ul>
          ) : null}
          {payload.fii ? (
            <p>
              FII flow predictor: <strong>{cell((payload.fii as Row).label)}</strong>{' '}
              <span className={s.muted}>(not graded until NSE FII data arrives, Phase 4)</span>
            </p>
          ) : null}
        </div>
      )
    });
  }

  if (module.levels.length) {
    tabs.push({
      id: 'levels',
      label: 'Levels',
      content: (
        <ul className={s.list}>
          {[...module.levels]
            .sort((a, b) => b.price - a.price)
            .map((level) => (
              <li key={level.name} className={s.level}>
                <span>{level.name}</span>
                <span className={s.mono}>{formatPrice(level.price)}</span>
              </li>
            ))}
        </ul>
      )
    });
  }

  tabs.push({
    id: 'method',
    label: 'Method',
    content: (
      <div className={s.stack}>
        {payload.formula ? <code className={s.formula}>{cell(payload.formula)}</code> : null}
        <p className={s.muted}>
          Session {module.underlying === 'ALL' ? '(market-wide)' : module.underlying} · data as of{' '}
          {module.data_ts ? formatIstTime(module.data_ts) : '—'} IST · computed for slot{' '}
          {module.run_slot}
        </p>
        {pending.length ? <p>Coming in later phases: {pending.join(', ')}.</p> : null}
        {unavailable.length ? <p>Not available: {unavailable.join(', ')}.</p> : null}
        <p className={s.muted}>
          Thresholds are starting values until calibrated on backfilled history. Decision support
          only.
        </p>
      </div>
    )
  });

  return (
    <InfoWindow
      title={title}
      kicker={`${module.label}${module.stale ? ' · STALE' : ''}`}
      tabs={tabs}
      onClose={onClose}
    />
  );
}
