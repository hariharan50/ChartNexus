import { describe, expect, it } from 'vitest';
import { buildGexCurveOption, withCrossings } from '../../app/lib/shared/charts/options/gex-curve';
import { buildGexTimelineOption } from '../../app/lib/shared/charts/options/gex-timeline';
import type { ChartTheme } from '../../app/lib/shared/charts/theme/types';

const theme = new Proxy({}, { get: () => '#888' }) as ChartTheme;
const fmt = (value: number) => String(value);

describe('gex curve', () => {
  it('inserts the zero crossing so each side ends at the flip', () => {
    expect(
      withCrossings([
        [100, -10],
        [110, 30]
      ])
    ).toEqual([
      [100, -10],
      [102.5, 0],
      [110, 30]
    ]);
  });

  it('draws each side only where the curve is on it', () => {
    const option = buildGexCurveOption(
      {
        points: [
          [100, -10],
          [110, 30]
        ],
        spot: 105,
        flip: 102.5,
        formatGex: fmt
      },
      theme
    ) as { series: { data: [number, number | null][] }[] };
    const [above, below] = option.series;
    expect(above!.data.map((p) => p[1])).toEqual([null, 0, 30]);
    expect(below!.data.map((p) => p[1])).toEqual([-10, 0, null]);
  });
});

describe('gex timeline', () => {
  it('shades only where spot is clearly below the flip', () => {
    const option = buildGexTimelineOption(
      {
        t: [1, 2, 3, 4],
        // 2: one point under the flip (inside the band); 3: 100 under.
        spot: [10_010, 9_999, 9_900, 10_050],
        flip: [10_000, 10_000, 10_000, 10_000],
        netTotal: [1, 1, -1, 1],
        current: 3,
        band: 0.001,
        formatTime: String,
        formatGex: fmt
      },
      theme
    ) as { series: { markArea?: { data: unknown[] } }[] };
    expect(option.series[1]!.markArea!.data).toEqual([[{ xAxis: 3 }, { xAxis: 4 }]]);
  });
});
