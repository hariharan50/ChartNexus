import type { EChartsCoreOption } from '../echarts-modules';
import type { ChartTheme } from '../theme/types';

/**
 * Spot against the gamma flip through the session, with net GEX behind them.
 *
 * Bands are shaded where spot sat clearly below the flip (negative gamma,
 * trending conditions), so the day reads at a glance as "pinned all morning, trended
 * after 2 pm". The scrubbed capture is marked. Pure: series in, option out.
 */
export interface GexTimelineInput {
  /** Capture times as epoch milliseconds. */
  t: number[];
  spot: number[];
  /** `null` where a capture had no flip. */
  flip: (number | null)[];
  netTotal: number[];
  /** Spot must be this share of spot below the flip to shade it (0.001 = 0.1%). */
  band?: number;
  /** Index of the capture on screen. */
  current: number;
  formatTime: (ms: number) => string;
  formatGex: (value: number) => string;
}

export function buildGexTimelineOption(
  input: GexTimelineInput,
  theme: ChartTheme
): EChartsCoreOption {
  const negativeBands: [{ xAxis: number }, { xAxis: number }][] = [];
  let start: number | null = null;
  input.t.forEach((time, i) => {
    const flip = input.flip[i];
    const spot = input.spot[i] ?? 0;
    // Same dead band as the regime read: a point under the flip is not a trend.
    const below = flip !== null && flip !== undefined && spot < flip - spot * (input.band ?? 0);
    if (below && start === null) start = time;
    if (!below && start !== null) {
      negativeBands.push([{ xAxis: start }, { xAxis: time }]);
      start = null;
    }
  });
  if (start !== null)
    negativeBands.push([{ xAxis: start }, { xAxis: input.t[input.t.length - 1] ?? start }]);

  const nowAt = input.t[input.current];

  return {
    backgroundColor: 'transparent',
    grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'axis',
      backgroundColor: theme.tooltipBg,
      borderWidth: 0,
      textStyle: { color: theme.tooltipText, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as { seriesName: string; value: [number, number | null] }[];
        const at = list[0]?.value[0] ?? 0;
        const lines = list
          .filter((item) => item.value[1] !== null && item.value[1] !== undefined)
          .map((item) =>
            item.seriesName === 'Net GEX'
              ? `Net GEX ${input.formatGex(item.value[1] ?? 0)}`
              : `${item.seriesName} ${Math.round(item.value[1] ?? 0).toLocaleString('en-IN')}`
          );
        return [input.formatTime(at), ...lines].join('<br/>');
      }
    },
    xAxis: {
      type: 'time',
      axisLine: { lineStyle: { color: theme.grid } },
      splitLine: { show: false },
      axisLabel: { color: theme.axis, fontSize: 11, formatter: input.formatTime, hideOverlap: true }
    },
    yAxis: [
      {
        type: 'value',
        scale: true,
        name: 'Price',
        nameTextStyle: { color: theme.axis, fontSize: 10 },
        splitLine: { lineStyle: { color: theme.grid, type: 'dashed' } },
        axisLabel: { color: theme.axis, fontSize: 11 }
      },
      {
        type: 'value',
        name: 'Net GEX',
        nameTextStyle: { color: theme.axis, fontSize: 10 },
        splitLine: { show: false },
        axisLabel: { color: theme.axis, fontSize: 11, formatter: input.formatGex }
      }
    ],
    series: [
      {
        name: 'Net GEX',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: 6,
        data: input.t.map((time, i) => {
          const value = input.netTotal[i] ?? 0;
          return {
            value: [time, value],
            itemStyle: { color: value >= 0 ? theme.up : theme.down, opacity: 0.35 }
          };
        }),
        z: 1
      },
      {
        name: 'Spot',
        type: 'line',
        data: input.t.map((time, i) => [time, input.spot[i] ?? null]),
        symbol: 'none',
        lineStyle: { color: theme.marker, width: 2 },
        itemStyle: { color: theme.marker },
        markArea: {
          silent: true,
          itemStyle: { color: theme.down, opacity: 0.08 },
          data: negativeBands
        },
        markLine:
          nowAt === undefined
            ? undefined
            : {
                symbol: 'none',
                silent: true,
                lineStyle: { color: theme.axis, type: 'dotted' },
                label: { show: false },
                data: [{ xAxis: nowAt }]
              },
        z: 3
      },
      {
        name: 'Gamma flip',
        type: 'line',
        data: input.t.map((time, i) => [time, input.flip[i] ?? null]),
        symbol: 'none',
        connectNulls: false,
        lineStyle: { color: '#22d3ee', width: 1.5, type: 'dashed' },
        itemStyle: { color: '#22d3ee' },
        z: 2
      }
    ]
  };
}
