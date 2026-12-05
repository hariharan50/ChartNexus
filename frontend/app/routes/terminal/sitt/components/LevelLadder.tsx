import { Fragment } from 'react';
import { formatPrice, formatSession } from '$contexts/sitt/format';
import type { LadderZone } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import s from './LevelLadder.module.css';

interface Props {
  zones: readonly LadderZone[] | null;
  reference: number | null;
  referenceDay: string | null;
  session: string | null;
}

const MAX_STRENGTH = 3;

/**
 * Every module's levels merged into zones, highest first, with the previous
 * close marked where it falls. Strength counts distinct modules behind a zone;
 * it grows as Gamma (Phase 3), Gap (Phase 4) and the profile (Phase 5) add theirs.
 */
export default function LevelLadder({ zones, reference, referenceDay, session }: Props) {
  if (!zones) return <p className={s.empty}>Loading levels…</p>;
  if (!zones.length || reference === null) {
    return <p className={s.empty}>No levels yet: index history has not been fetched.</p>;
  }
  const markerAt = zones.findIndex((zone) => zone.side !== 'above');
  const marker = (
    <li className={s.reference} aria-label="Previous close">
      <span>prev close {formatSession(referenceDay)}</span>
      <span className={s.price}>{formatPrice(reference)}</span>
    </li>
  );
  return (
    <section className={s.card} aria-labelledby="sitt-ladder">
      <h2 id="sitt-ladder" className={s.heading}>
        Level ladder <span className={s.sub}>for {formatSession(session)}</span>
      </h2>
      <ol className={s.list}>
        {zones.map((zone, index) => (
          <Fragment key={`${zone.low}-${zone.high}`}>
            {index === markerAt && zone.side === 'below' ? marker : null}
            <li className={cx(s.zone, s[zone.side])}>
              <span className={s.price}>
                {formatPrice(zone.high)}
                {zone.high !== zone.low ? ` – ${formatPrice(zone.low)}` : ''}
              </span>
              <span className={s.names}>{zone.levels.map((level) => level.name).join(' · ')}</span>
              <span
                className={s.strength}
                title={`${zone.strength} source${zone.strength > 1 ? 's' : ''}: ${zone.sources.join(', ')}`}
              >
                {Array.from({ length: MAX_STRENGTH }, (_, i) => (
                  <span key={i} className={cx(s.dot, i < zone.strength && s.on)} />
                ))}
              </span>
            </li>
          </Fragment>
        ))}
        {markerAt === -1 ? marker : null}
      </ol>
    </section>
  );
}
