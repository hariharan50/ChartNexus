import { describe, expect, it } from 'vitest';
import {
  confluenceRows,
  defendedStrikes,
  eventLabel,
  expectedRange,
  expiryRead,
  fmtMinutes,
  frameBars,
  frameLevels,
  regimeRead,
  type GexFrame,
  type GexView
} from '../../app/routes/terminal/options/gamma-exposure/gex-data';

/** The behaviour reads on the Gamma Exposure page: regime, levels, expiry, confluence. */

const STRIKES = [24_500, 24_550, 24_600, 24_650, 24_700];

function frame(overrides: Partial<GexFrame> = {}): GexFrame {
  return {
    t: '2026-08-06T05:00:00Z', // 10:30 IST
    spot: 24_636,
    atm: 24_650,
    call_gex: [1, 2, 3, 4, 5],
    put_gex: [-5, -4, -3, -2, -1],
    net_total: 3,
    abs_total: 30,
    call_wall: 24_700,
    put_wall: 24_500,
    gamma_flip: 24_603,
    net_cross: 24_641,
    pin_strike: 24_650,
    max_pain: 24_650,
    pcr: 1.1,
    minutes_to_expiry: 3_000,
    atm_concentration: 0.4,
    curve: [],
    ...overrides
  };
}

function view(frames: GexFrame[], overrides: Partial<GexView> = {}): GexView {
  return {
    instrument_id: 'NIFTY',
    symbol: 'NIFTY',
    expiry_date: '2026-08-11',
    lot_size: 65,
    spot: frames[frames.length - 1]?.spot ?? 0,
    atm_strike: 24_650,
    open_ts: frames[0]?.t ?? '',
    now_ts: frames[frames.length - 1]?.t ?? '',
    data_quality: 'intraday',
    open_is_estimated: false,
    iv_coverage: 1,
    strikes: STRIKES,
    t: frames.map((f) => f.t),
    frames,
    ...overrides
  };
}

describe('regimeRead', () => {
  it('uses the server regime and measures spot against the flip', () => {
    const read = regimeRead(frame({ regime: 'positive' }));
    expect(read.regime).toBe('positive');
    expect(read.flipGap).toBe(33);
  });

  it('derives the regime from the flip when an older server sends none', () => {
    expect(regimeRead(frame({ spot: 24_550 })).regime).toBe('negative');
    // 23 points under a 24,603 flip is inside the 0.1% band: in transition.
    expect(regimeRead(frame({ spot: 24_580 })).regime).toBe('mixed');
    expect(regimeRead(frame({ gamma_flip: null, net_total: -2 })).basis).toBe('total');
  });
});

describe('levels and ranges', () => {
  it('lists six levels including the pin and max pain, each with a role', () => {
    const levels = frameLevels(frame());
    expect(levels.map((l) => l.id)).toEqual([
      'callWall',
      'putWall',
      'gammaFlip',
      'netCross',
      'pinStrike',
      'maxPain'
    ]);
    expect(levels.every((l) => l.role.length > 0)).toBe(true);
  });

  it('gives the wall range and whether spot is inside it', () => {
    expect(expectedRange(frame())).toEqual({ low: 24_500, high: 24_700, width: 200, inside: true });
    expect(expectedRange(frame({ call_wall: null }))).toBeNull();
  });
});

describe('India writers view', () => {
  it('draws every side as negative exposure and picks the most defended strikes', () => {
    const bars = frameBars(STRIKES, frame(), new Set(STRIKES), 'writers');
    expect(bars.every((bar) => bar.callGex <= 0 && bar.putGex <= 0)).toBe(true);
    expect(bars[0]?.net).toBe(-6);
    // abs is 6 everywhere: the first three in order stay the pick.
    expect(defendedStrikes(bars)).toHaveLength(3);
  });
});

describe('expiryRead', () => {
  it('flags a broken wall on expiry afternoon as a squeeze watch', () => {
    const late = frame({ t: '2026-08-11T08:30:00Z', minutes_to_expiry: 60, spot: 24_720 }); // 14:00 IST
    const read = expiryRead(view([frame({ atm_concentration: 0.2 }), late]), 1);
    expect(read.isExpiryDay).toBe(true);
    expect(read.alert).toBe('wallBroken');
    expect(read.buildUp).toBeCloseTo(2);
  });

  it('flags pin risk next to the pin strike, and nothing before 13:30', () => {
    const pinned = frame({ t: '2026-08-11T08:30:00Z', minutes_to_expiry: 60, spot: 24_655 });
    expect(expiryRead(view([pinned]), 0).alert).toBe('pinRisk');
    const morning = frame({ t: '2026-08-11T04:30:00Z', minutes_to_expiry: 300, spot: 24_720 });
    expect(expiryRead(view([morning]), 0).alert).toBeNull();
  });

  it('says nothing on a day that is not expiry', () => {
    expect(expiryRead(view([frame({ spot: 24_720 })]), 0).alert).toBeNull();
  });
});

describe('confluence and labels', () => {
  it('reports PCR change since the first capture and the pin agreeing with max pain', () => {
    const rows = confluenceRows(view([frame({ pcr: 0.9 }), frame({ pcr: 1.1 })]), 1);
    const pcr = rows.find((row) => row.label === 'PCR (OI)');
    expect(pcr?.note).toContain('+0.20');
    expect(pcr?.note).toContain('more put writing');
    expect(rows.find((row) => row.label === 'Pin strike')?.note).toContain('agrees with Max Pain');
  });

  it('labels a flip crossing and formats time to expiry', () => {
    expect(
      eventLabel({ t: '', before: 'above', after: 'below', spot: 24_590, flip: 24_603.4 })
    ).toContain('turned negative');
    expect(fmtMinutes(3_000)).toBe('2d 2h');
    expect(fmtMinutes(200)).toBe('3h 20m');
    expect(fmtMinutes(null)).toBe('—');
  });
});
