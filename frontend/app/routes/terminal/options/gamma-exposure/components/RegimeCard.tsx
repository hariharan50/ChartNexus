import { cx } from '$shared/ui/cx';
import {
  fmtGex,
  fmtStrike,
  REGIME_COPY,
  regimeRead,
  type GexFrame,
  type SignModel
} from '../gex-data';
import s from './Insights.module.css';

/** What kind of day the book is set up for, at the frame on screen. */
export default function RegimeCard({ frame, model }: { frame: GexFrame; model: SignModel }) {
  const read = regimeRead(frame);
  const copy = REGIME_COPY[read.regime];
  const flip = frame.gamma_flip;

  return (
    <section
      className={cx(s.panel, s.regime, read.regime !== 'unknown' && s[read.regime])}
      aria-label="Gamma regime"
    >
      <div>
        <div className={s.regimeHead}>
          <span className={s.badge}>{copy.title}</span>
          <span className={s.tagline}>{copy.tagline}</span>
        </div>
        <p className={s.facts}>
          <span>
            Spot <strong>{fmtStrike(frame.spot)}</strong>
          </span>
          <span>
            Flip <strong>{flip === null ? '—' : fmtStrike(Math.round(flip))}</strong>
          </span>
          {read.flipGap !== null ? (
            <span>
              Spot is{' '}
              <strong className={read.flipGap >= 0 ? s.up : s.down}>
                {Math.abs(Math.round(read.flipGap))} pts (
                {Math.abs(read.flipGapPct ?? 0).toFixed(2)}%){' '}
                {read.flipGap >= 0 ? 'above' : 'below'}
              </strong>{' '}
              the flip
            </span>
          ) : (
            <span>No flip in range: read from the total&apos;s sign</span>
          )}
          <span>
            Net GEX{' '}
            <strong className={frame.net_total >= 0 ? s.up : s.down}>
              {fmtGex(frame.net_total)}
            </strong>
          </span>
        </p>
        {copy.buyers ? <p className={s.sideNote}>{copy.buyers}</p> : null}
        {copy.sellers ? <p className={s.sideNote}>{copy.sellers}</p> : null}
      </div>
      <div>
        <p className={s.sub}>What to expect</p>
        <ul className={s.expect}>
          {copy.expect.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <p className={s.caveat}>
          GEX describes the kind of day, not its direction.{' '}
          {model === 'writers'
            ? 'The regime uses the dealer convention; the bars below show the India writers view.'
            : 'Read with the dealer convention; in India writers are often short both sides, so treat the regime as a guide.'}{' '}
          Educational, not investment advice.
        </p>
      </div>
    </section>
  );
}
