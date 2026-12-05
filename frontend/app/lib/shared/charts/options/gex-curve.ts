import type { EChartsCoreOption } from '../echarts-modules';
import type { ChartTheme } from '../theme/types';

/**
 * Total net GEX against a hypothetical spot: the curve behind the gamma flip.
 *
 * The flip is not a strike read off the bars; it is the price at which the
 * whole book would be gamma-neutral, found by repricing every option at other
 * spot levels. This draws that repricing: above zero (shaded with the up
 * colour) hedging damps moves, below zero (down colour) it amplifies them.
 * Pure: points in, ECharts option out.
 */
export interface GexCurveInput {
  /** `[level, net GEX in Cr / 1%]`, ascending by level. */
  points: [number, number][];
  spot: number;
  flip: number | null;
  formatGex: (value: number) => string;
}

export function buildGexCurveOption(input: GexCurveInput, theme: ChartTheme): EChartsCoreOption {
  // Each side is drawn only where the curve is on it, meeting at the interpolated
  // zero crossing, so neither series lays a flat line along zero.
  const points = withCrossings(input.points);
  const above = points.map(([level, value]) => [level, value >= 0 ? value : null]);
  const below = points.map(([level, value]) => [level, value <= 0 ? value : null]);
  const lines: Record<string, unknown>[] = [
    {
      xAxis: input.spot,
      lineStyle: { color: theme.marker, type: 'solid', width: 1.5 },
      label: { formatter: 'Spot', color: theme.axis, fontSize: 10, position: 'end' }
    }
  ];
  if (input.flip !== null) {
    lines.push({
      xAxis: input.flip,
      lineStyle: { color: '#22d3ee', type: 'dashed', width: 1.5 },
      label: { formatter: 'Flip', color: '#22d3ee', fontSize: 10, position: 'insideEndBottom' }
    });
  }

  return {
    backgroundColor: 'transparent',
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis',
      backgroundColor: theme.tooltipBg,
      borderWidth: 0,
      textStyle: { color: theme.tooltipText, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as { value: [number, number | null] }[];
        const level = list[0]?.value[0] ?? 0;
        const net = list.find((item) => item.value[1] !== null)?.value[1] ?? 0;
        return `If spot were ${Math.round(level).toLocaleString('en-IN')}<br/>Net GEX ${input.formatGex(net)}`;
      }
    },
    xAxis: {
      type: 'value',
      scale: true,
      axisLine: { lineStyle: { color: theme.grid } },
      splitLine: { show: false },
      axisLabel: { color: theme.axis, fontSize: 11, hideOverlap: true }
    },
    yAxis: {
      type: 'value',
      name: 'Net GEX (Cr / 1%)',
      nameTextStyle: { color: theme.axis, fontSize: 10 },
      splitLine: { lineStyle: { color: theme.grid, type: 'dashed' } },
      axisLabel: { color: theme.axis, fontSize: 11, formatter: input.formatGex }
    },
    series: [
      {
        name: 'Damping',
        type: 'line',
        data: above,
        symbol: 'none',
        smooth: true,
        lineStyle: { color: theme.up, width: 2 },
        areaStyle: { color: theme.up, opacity: 0.18 },
        markLine: { symbol: 'none', silent: true, data: lines }
      },
      {
        name: 'Amplifying',
        type: 'line',
        data: below,
        symbol: 'none',
        smooth: true,
        lineStyle: { color: theme.down, width: 2 },
        areaStyle: { color: theme.down, opacity: 0.18 }
      }
    ]
  };
}

/** The points with a `[level, 0]` inserted wherever the curve changes sign. */
export function withCrossings(points: [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  points.forEach((point, i) => {
    const prior = points[i - 1];
    if (prior && prior[1] !== 0 && point[1] !== 0 && prior[1] < 0 !== point[1] < 0) {
      const share = prior[1] / (prior[1] - point[1]);
      out.push([prior[0] + share * (point[0] - prior[0]), 0]);
    }
    out.push(point);
  });
  return out;
}
