import { useMemo } from 'react';
import EChart from '$shared/charts/EChart';
import { buildGexCurveOption } from '$shared/charts/options/gex-curve';
import { useChartTheme } from '$shared/charts/theme/use-chart-theme';
import { fmtGex, type GexFrame } from '../gex-data';
import s from './Insights.module.css';

/** The book's total net GEX if spot moved: where it crosses zero is the flip. */
export default function GexProfileCurve({ frame }: { frame: GexFrame }) {
  const theme = useChartTheme();
  const points = useMemo(() => frame.curve ?? [], [frame.curve]);
  const option = useMemo(
    () =>
      buildGexCurveOption(
        { points, spot: frame.spot, flip: frame.gamma_flip, formatGex: fmtGex },
        theme
      ),
    [points, frame.spot, frame.gamma_flip, theme]
  );
  return (
    <section className={s.panel} aria-label="Gamma profile curve">
      <h3 className={s.title}>Gamma profile: net GEX if spot moved</h3>
      <p className={s.sub}>
        Every option repriced at other spot levels. Green: hedging damps moves. Red: hedging
        amplifies them. The flip is where the curve crosses zero.
      </p>
      {points.length > 1 ? (
        <EChart option={option} className={s.chart} />
      ) : (
        <p className={s.empty}>No curve for this capture.</p>
      )}
    </section>
  );
}
