import { cx } from '$shared/ui/cx';
import { confluenceRows, type GexView } from '../gex-data';
import s from './Insights.module.css';

/** The regime beside PCR, Max Pain, the pin and the wall range: facts, not a score. */
export default function ConfluencePanel({ view, index }: { view: GexView; index: number }) {
  const rows = confluenceRows(view, index);
  return (
    <section className={s.panel} aria-label="Confluence">
      <h3 className={s.title}>Confluence</h3>
      <p className={s.sub}>
        GEX sets the kind of day. PCR shows who is adding positions, Max Pain the expiry magnet; use
        price action for timing.
      </p>
      <dl className={s.rows}>
        {rows.map((row) => (
          <div key={row.label} className={s.row}>
            <dt className={s.rowLabel}>{row.label}</dt>
            <dd className={s.rowValue}>
              <strong className={cx(row.tone === 'up' && s.up, row.tone === 'down' && s.down)}>
                {row.value}
              </strong>
              <span className={s.note}>{row.note}</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
