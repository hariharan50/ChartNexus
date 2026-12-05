import { useMemo } from 'react';
import EChart from '$shared/charts/EChart';
import { buildGexTimelineOption } from '$shared/charts/options/gex-timeline';
import { useChartTheme } from '$shared/charts/theme/use-chart-theme';
import { cx } from '$shared/ui/cx';
import { eventLabel, FLIP_BAND, fmtGex, timeOfDay, type GexView } from '../gex-data';
import s from './Insights.module.css';

/** Spot vs the flip through the session, and every time the regime changed. */
export default function RegimeTimeline({ view, current }: { view: GexView; current: number }) {
  const theme = useChartTheme();
  const option = useMemo(
    () =>
      buildGexTimelineOption(
        {
          t: view.frames.map((frame) => Date.parse(frame.t)),
          spot: view.frames.map((frame) => frame.spot),
          flip: view.frames.map((frame) => frame.gamma_flip),
          netTotal: view.frames.map((frame) => frame.net_total),
          current,
          band: FLIP_BAND,
          formatTime: (ms) => timeOfDay(new Date(ms).toISOString()),
          formatGex: fmtGex
        },
        theme
      ),
    [view, current, theme]
  );
  const events = view.events ?? [];

  return (
    <section className={s.panel} aria-label="Regime through the session">
      <h3 className={s.title}>Regime through the session</h3>
      <p className={s.sub}>
        Spot (solid) against the gamma flip (dashed). Shaded: spot more than 0.1% below the flip,
        negative gamma.
      </p>
      {view.frames.length > 1 ? (
        <EChart option={option} className={s.chart} />
      ) : (
        <p className={s.empty}>Not enough captures yet.</p>
      )}
      {events.length ? (
        <ul className={s.events} aria-label="Flip crossings">
          {events.map((event) => (
            <li key={event.t} className={s.event}>
              <span className={s.eventTime}>{timeOfDay(event.t)}</span>
              <span className={cx(event.after === 'below' ? s.toDown : s.toUp)}>
                {eventLabel(event)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className={s.sub}>No flip crossing so far this session: the regime has held.</p>
      )}
    </section>
  );
}
