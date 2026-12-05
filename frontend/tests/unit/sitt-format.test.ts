import { describe, expect, it } from 'vitest';
import {
  chipTitle,
  dayTypeSplit,
  formatChange,
  formatCountdown,
  formatPrice,
  formatScore,
  formatSession,
  formatValue,
  formatZ,
  safeLink,
  scoreTone
} from '../../app/lib/contexts/sitt/format';
import type { TickerChip } from '../../app/lib/contexts/sitt/types';

describe('SITT formatting', () => {
  it('formats changes by unit, with a direction arrow', () => {
    expect(formatChange(1.6, 'pct')).toBe('▲1.60%');
    expect(formatChange(-9, 'bp')).toBe('▼9.0 bp');
    expect(formatChange(0, 'pct')).toBe('0.00%');
    expect(formatChange(null, 'pct')).toBe('—');
  });

  it('never shows a made-up value', () => {
    expect(formatValue(null)).toBe('—');
    expect(formatZ(null)).toBe('');
  });

  it('formats z-scores with a sign', () => {
    expect(formatZ(2.14)).toBe('z +2.1');
    expect(formatZ(-1.06)).toBe('z -1.1');
  });

  it('counts down in the most useful unit', () => {
    expect(formatCountdown(0)).toBe('0:00');
    expect(formatCountdown(22 * 60 + 14)).toBe('22:14');
    expect(formatCountdown(2 * 3600 + 5 * 60)).toBe('2h 05m');
    expect(formatCountdown(86_400 + 3 * 3600)).toBe('1d 3h');
  });

  it('says a stale chip is never scored', () => {
    const chip: TickerChip = {
      key: 'BRENT',
      label: 'Brent',
      group: 'macro',
      value: 88,
      change: -3.2,
      unit: 'pct',
      zscore: -1.8,
      flash: false,
      stale: true,
      tone: 'bullish',
      data_ts: '2026-12-04T13:36:00Z',
      source: 'yahoo'
    };
    const title = chipTitle(chip);
    expect(title).toContain('since the 15:30 IST close');
    expect(title).toContain('STALE');
  });

  it('formats module scores and their tone', () => {
    expect(formatScore(60.8)).toBe('+61');
    expect(formatScore(-82.8)).toBe('-83');
    expect(formatScore(null)).toBe('—');
    expect(scoreTone(60)).toBe('bullish');
    expect(scoreTone(-20)).toBe('bearish');
    expect(scoreTone(14)).toBe('flat');
    expect(scoreTone(null)).toBe('flat');
  });

  it('formats index prices and session dates', () => {
    expect(formatPrice(25698.9)).toBe('25,698.9');
    expect(formatPrice(null)).toBe('—');
    expect(formatSession('2026-12-07')).toMatch(/Mon.*7.*Dec/);
    expect(formatSession(null)).toBe('—');
  });
});

describe('safeLink', () => {
  it('keeps absolute http(s) links', () => {
    expect(safeLink('https://economictimes.indiatimes.com/a.cms')).toBe(
      'https://economictimes.indiatimes.com/a.cms'
    );
    expect(safeLink('http://example.test/x')).toBe('http://example.test/x');
  });

  it('refuses scripts, data and relative links', () => {
    expect(safeLink('javascript:alert(1)')).toBeNull();
    expect(safeLink('data:text/html,hi')).toBeNull();
    expect(safeLink('/relative/path')).toBeNull();
    expect(safeLink('')).toBeNull();
  });
});

describe('dayTypeSplit', () => {
  it('keeps the fixed order and adds up to exactly 100', () => {
    const split = dayTypeSplit({ trend: 0.333, range: 0.333, trap: 0.334, other: 0 });
    expect(split.map((part) => part.label)).toEqual(['trend', 'range', 'trap']);
    expect(split.reduce((sum, part) => sum + part.percent, 0)).toBe(100);
    expect(split.find((part) => part.label === 'trap')?.percent).toBe(34);
  });

  it('is empty without probabilities', () => {
    expect(dayTypeSplit(undefined)).toEqual([]);
    expect(dayTypeSplit({ trend: 0, range: 0 })).toEqual([]);
  });
});
