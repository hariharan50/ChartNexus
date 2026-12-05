import type { ChipUnit, TickerChip } from './types';

/** "▲1.6%", "▼9 bp", "—" when there is nothing to show. */
export function formatChange(change: number | null, unit: ChipUnit): string {
  if (change === null || Number.isNaN(change)) return '—';
  const arrow = change > 0 ? '▲' : change < 0 ? '▼' : '';
  const size = Math.abs(change);
  if (unit === 'bp') return `${arrow}${size.toFixed(1)} bp`;
  if (unit === 'pts') return `${arrow}${size.toFixed(1)}`;
  return `${arrow}${size.toFixed(2)}%`;
}

/** Prices to a sensible precision for their size. */
export function formatValue(value: number | null): string {
  if (value === null || Number.isNaN(value)) return '—';
  const size = Math.abs(value);
  const digits = size >= 1000 ? 1 : size >= 10 ? 2 : 3;
  return value.toLocaleString('en-IN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  });
}

export function formatZ(z: number | null): string {
  if (z === null || Number.isNaN(z)) return '';
  return `z ${z > 0 ? '+' : ''}${z.toFixed(1)}`;
}

/** "22:14" or "2h 05m" or "1d 3h" until the bell. */
export function formatCountdown(seconds: number): string {
  if (seconds <= 0) return '0:00';
  const days = Math.floor(seconds / 86_400);
  const hours = Math.floor((seconds % 86_400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${String(minutes).padStart(2, '0')}m`;
  return `${minutes}:${String(secs).padStart(2, '0')}`;
}

/** Short IST clock time for a data timestamp. */
export function formatIstTime(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  });
}

export function chipTitle(chip: TickerChip): string {
  const parts = [
    `${chip.label}: ${formatValue(chip.value)}`,
    `${formatChange(chip.change, chip.unit)} since the 15:30 IST close`
  ];
  if (chip.zscore !== null) parts.push(`${formatZ(chip.zscore)} vs the same window, 20 sessions`);
  parts.push(`as of ${formatIstTime(chip.data_ts)} IST${chip.source ? ` · ${chip.source}` : ''}`);
  if (chip.stale) parts.push('STALE: not used in any score');
  return parts.join('\n');
}

/** A module score, signed, or a dash when there is none. */
export function formatScore(score: number | null): string {
  if (score === null) return '—';
  return `${score > 0 ? '+' : ''}${score.toFixed(0)}`;
}

/** An index price, grouped, with up to one decimal. */
export function formatPrice(price: number | null | undefined): string {
  if (price === null || price === undefined || !Number.isFinite(price)) return '—';
  return price.toLocaleString('en-IN', { maximumFractionDigits: 1, minimumFractionDigits: 1 });
}

/** bullish / bearish / flat tone of a −100..+100 score. ±15 is neutral, as the MPI labels. */
export function scoreTone(score: number | null): 'bullish' | 'bearish' | 'flat' {
  if (score === null || Math.abs(score) < 15) return 'flat';
  return score > 0 ? 'bullish' : 'bearish';
}

/** "Mon 7 Dec" for a YYYY-MM-DD session date. */
export function formatSession(day: string | null): string {
  if (!day) return '—';
  const [y, m, d] = day.split('-').map(Number);
  if (!y || !m || !d) return day;
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC'
  });
}

/**
 * A headline link from an RSS feed, or `null`. Feed text is untrusted: only
 * absolute http(s) URLs become links, so no `javascript:` or relative URL
 * ever reaches an `href`.
 */
export function safeLink(link: string): string | null {
  try {
    const url = new URL(link);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
  } catch {
    return null;
  }
}

export type DayTypeLabel = 'trend' | 'range' | 'trap' | 'other';

/** The Day-Type Predictor's probabilities in a fixed order, each as a whole-number
 * percent that together add up to 100 (largest remainder), zero shares dropped. */
export function dayTypeSplit(
  probabilities: Partial<Record<DayTypeLabel, number>> | undefined
): { label: DayTypeLabel; percent: number }[] {
  const order: DayTypeLabel[] = ['trend', 'range', 'trap', 'other'];
  const raw = order.map((label) => Math.max(0, probabilities?.[label] ?? 0));
  const total = raw.reduce((sum, value) => sum + value, 0);
  if (total <= 0) return [];
  const exact = raw.map((value) => (value / total) * 100);
  const floors = exact.map(Math.floor);
  let left = 100 - floors.reduce((sum, value) => sum + value, 0);
  const byRemainder = exact
    .map((value, i) => ({ i, rest: value - Math.floor(value) }))
    .sort((a, b) => b.rest - a.rest);
  for (const { i } of byRemainder) {
    if (left <= 0) break;
    floors[i] = (floors[i] ?? 0) + 1;
    left -= 1;
  }
  return order
    .map((label, i) => ({ label, percent: floors[i] ?? 0 }))
    .filter((part) => part.percent > 0);
}
