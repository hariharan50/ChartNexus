import s from './GexProfile.module.css';

export interface StrikeExposure {
  strike: number;
  call_gex: number;
  put_gex: number;
  call_oi: number;
  put_oi: number;
}

interface Props {
  profile: StrikeExposure[];
  spot: number | null;
  flip: number | null;
}

const WIDTH = 300;
const HEIGHT = 96;
const MID = HEIGHT / 2;

/**
 * Gamma exposure by strike: calls up (dealer long), puts down (dealer short),
 * spot as a solid line and the flip as a dashed one. Crore per 1% move.
 */
export default function GexProfile({ profile, spot, flip }: Props) {
  const head = profile.at(0);
  const tail = profile.at(-1);
  if (!head || !tail || profile.length < 2) return null;
  const first = head.strike;
  const last = tail.strike;
  const span = last - first || 1;
  const peak = Math.max(
    ...profile.map((row) => Math.max(Math.abs(row.call_gex), Math.abs(row.put_gex))),
    1e-9
  );
  const x = (strike: number) => ((strike - first) / span) * (WIDTH - 4) + 2;
  const bar = Math.max(1, (WIDTH / profile.length) * 0.7);
  const inRange = (value: number | null): value is number =>
    value !== null && value >= first && value <= last;
  const biggest = profile.reduce((a, b) =>
    Math.abs(b.call_gex) + Math.abs(b.put_gex) > Math.abs(a.call_gex) + Math.abs(a.put_gex) ? b : a
  );

  return (
    <figure className={s.figure}>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className={s.svg}
        role="img"
        aria-label={`Gamma exposure by strike from ${first} to ${last}; largest at ${biggest.strike}`}
      >
        <line x1={0} x2={WIDTH} y1={MID} y2={MID} className={s.axis} />
        {profile.map((row) => {
          const up = (Math.abs(row.call_gex) / peak) * (MID - 2);
          const down = (Math.abs(row.put_gex) / peak) * (MID - 2);
          return (
            <g key={row.strike}>
              <title>
                {`${row.strike}: calls ${row.call_gex.toFixed(1)} cr, puts ${row.put_gex.toFixed(1)} cr`}
              </title>
              <rect
                x={x(row.strike) - bar / 2}
                y={MID - up}
                width={bar}
                height={up}
                className={s.call}
              />
              <rect
                x={x(row.strike) - bar / 2}
                y={MID}
                width={bar}
                height={down}
                className={s.put}
              />
            </g>
          );
        })}
        {inRange(flip) ? (
          <line x1={x(flip)} x2={x(flip)} y1={0} y2={HEIGHT} className={s.flip} />
        ) : null}
        {inRange(spot) ? (
          <line x1={x(spot)} x2={x(spot)} y1={0} y2={HEIGHT} className={s.spot} />
        ) : null}
      </svg>
      <figcaption className={s.caption}>
        <span>{first}</span>
        <span>
          <i className={s.keySpot} /> spot <i className={s.keyFlip} /> flip
        </span>
        <span>{last}</span>
      </figcaption>
    </figure>
  );
}
