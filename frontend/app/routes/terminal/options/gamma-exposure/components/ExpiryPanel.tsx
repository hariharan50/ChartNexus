import { cx } from '$shared/ui/cx';
import { expiryRead, fmtStrike, type GexView } from '../gex-data';
import s from './Insights.module.css';

/** Time to expiry, how concentrated gamma is, and the expiry-afternoon watch. */
export default function ExpiryPanel({ view, index }: { view: GexView; index: number }) {
  const read = expiryRead(view, index);
  const frame = view.frames[index];
  const pct = Math.round(read.concentration * 100);

  return (
    <section className={s.panel} aria-label="Expiry and gamma build-up">
      <h3 className={s.title}>Expiry &amp; gamma build-up</h3>
      <p className={s.sub}>
        ATM gamma grows sharply into expiry. After 1:30 pm on expiry day small moves force big
        hedges.
      </p>

      {read.alert === 'wallBroken' ? (
        <p className={cx(s.alert, s.alertSqueeze)} role="status">
          Squeeze watch: spot has broken a gamma wall on expiry afternoon. Writers may have to cover
          fast and OTM premiums can jump.
        </p>
      ) : read.alert === 'pinRisk' ? (
        <p className={cx(s.alert, s.alertPin)} role="status">
          Pin risk: spot is within 0.3% of the pin strike
          {frame?.pin_strike ? ` (${fmtStrike(frame.pin_strike)})` : ''} on expiry afternoon. Price
          tends to be dragged back to it.
        </p>
      ) : null}

      <dl className={s.rows}>
        <div className={s.row}>
          <dt className={s.rowLabel}>Time to expiry</dt>
          <dd className={s.rowValue}>
            <strong>{read.timeLeft}</strong>
            <span className={s.note}>
              {read.isExpiryDay
                ? 'Expiry day: gamma is at its most explosive.'
                : 'Gamma builds as expiry nears.'}
            </span>
          </dd>
        </div>
        <div className={s.row}>
          <dt className={s.rowLabel}>ATM gamma share</dt>
          <dd className={s.rowValue}>
            <strong>{pct}%</strong> of all gamma within two strikes of spot
            <div className={s.meter} aria-hidden="true">
              <div className={s.meterFill} style={{ width: `${Math.min(100, pct)}%` }} />
            </div>
          </dd>
        </div>
        <div className={s.row}>
          <dt className={s.rowLabel}>Build-up</dt>
          <dd className={s.rowValue}>
            <strong>{read.buildUp === null ? '—' : `${read.buildUp.toFixed(1)}×`}</strong> the
            session&apos;s first capture
            <span className={s.note}>
              {read.buildUp !== null && read.buildUp >= 1.5
                ? 'Gamma is piling up near the money: pinning or a squeeze gets likelier.'
                : 'No unusual build-up near the money.'}
            </span>
          </dd>
        </div>
      </dl>
    </section>
  );
}
