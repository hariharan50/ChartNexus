import { useEffect, useState } from 'react';
import { formatCountdown } from '$contexts/sitt/format';
import type { SittFeed, SittMode, SittModule } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import s from './SittHeader.module.css';

export type Underlying = 'NIFTY' | 'SENSEX';

const MODES: { id: SittMode; label: string; key: string }[] = [
  { id: 'pre_market', label: 'Pre-market', key: '1' },
  { id: 'live', label: 'Live', key: '2' },
  { id: 'review', label: 'Review', key: '3' }
];

const FEED_LABELS: Record<string, string> = {
  kite: 'Kite',
  fyers: 'Fyers',
  yahoo: 'Global',
  fred: 'FRED',
  options: 'Options',
  nse: 'NSE',
  calendar: 'Calendar',
  news: 'News',
  history: 'History'
};

const STATUS_WORD: Record<string, string> = { degraded: 'delayed', down: 'down', unknown: '' };

const SUBTITLE: Record<SittMode, string> = {
  pre_market: 'Pre-market plan for',
  live: 'Live session',
  review: 'Review of'
};

interface Props {
  feeds: readonly SittFeed[];
  nextOpen: string | null;
  clockMode: SittMode | null;
  mode: SittMode | null;
  onMode: (mode: SittMode) => void;
  underlying: Underlying;
  onUnderlying: (underlying: Underlying) => void;
  /** The session the snapshot is for (YYYY-MM-DD). */
  session: string | null;
  bias: SittModule | undefined;
  dayType: SittModule | undefined;
  onOpenBias: () => void;
}

/** Counts down to the next 09:15 IST bell, ticking locally between polls. */
function useSecondsUntil(target: string | null): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  if (!target || now === null) return null;
  return Math.max(0, Math.round((new Date(target).getTime() - now) / 1000));
}

function sessionLabel(day: string | null): string {
  if (!day) return '';
  return new Date(`${day}T00:00:00Z`).toLocaleDateString('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC'
  });
}

/** "STRONG BULL +55" -> "Strong bull": the score is already shown large. */
function sentence(label: string): string {
  const lower = label.replace(/\s*[+\-−]?\d+(\.\d+)?$/, '').toLowerCase();
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}

/** Title, feeds, mode / index switches, countdown, and the Master Bias bar. */
export default function SittHeader({
  feeds,
  nextOpen,
  clockMode,
  mode,
  onMode,
  underlying,
  onUnderlying,
  session,
  bias,
  dayType,
  onOpenBias
}: Props) {
  const seconds = useSecondsUntil(nextOpen);
  const score = bias && !bias.stale && bias.score !== null ? Math.round(bias.score) : null;
  const tone = score === null ? 'flat' : score > 0 ? 'bullish' : score < 0 ? 'bearish' : 'flat';
  const confidence = bias?.payload.confidence;
  const position = score === null ? 50 : (score + 100) / 2;
  const subtitle = mode ? `${SUBTITLE[mode]} ${sessionLabel(session)}` : '';

  return (
    <header className={s.head}>
      <div className={s.top}>
        <div className={s.brand}>
          <h1 className={s.title} title="SITT — Super Intelligence Trade Terminal">
            ChartNexus · Intelligence
            {subtitle ? <span className={s.titleSub}>{subtitle}</span> : null}
          </h1>
          <ul className={s.feeds} aria-label="Data feeds">
            {feeds.map((feed) => (
              <li
                key={feed.source}
                className={cx(s.feed, s[feed.status])}
                title={`${FEED_LABELS[feed.source] ?? feed.source}: ${feed.status}${
                  feed.detail ? ` (${feed.detail})` : ''
                }`}
              >
                <span className={s.dot} aria-hidden="true" />
                {FEED_LABELS[feed.source] ?? feed.source}
                {feed.status !== 'ok' && STATUS_WORD[feed.status] ? (
                  <span className={s.word}>{STATUS_WORD[feed.status]}</span>
                ) : (
                  <span className={s.srOnly}>: {feed.status}</span>
                )}
              </li>
            ))}
          </ul>
        </div>

        <div className={s.controls}>
          <div className={s.segment} role="group" aria-label="Mode">
            {MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                className={cx(s.segBtn, mode === item.id && s.segOn)}
                aria-pressed={mode === item.id}
                onClick={() => onMode(item.id)}
                title={`${item.label} (${item.key})${clockMode === item.id ? ' · now' : ''}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className={s.segment} role="group" aria-label="Index">
            {(['NIFTY', 'SENSEX'] as const).map((name) => (
              <button
                key={name}
                type="button"
                className={cx(s.segBtn, underlying === name && s.segOn)}
                aria-pressed={underlying === name}
                onClick={() => onUnderlying(name)}
                title={`${name} (${name[0]})`}
              >
                {name}
              </button>
            ))}
          </div>
          <div className={s.countdown} aria-live="off">
            Open in {seconds === null ? '—' : formatCountdown(seconds)}
          </div>
        </div>
      </div>

      <button
        type="button"
        className={cx(s.bias, s[tone])}
        onClick={onOpenBias}
        disabled={!bias}
        title="Open the Master Bias breakdown"
      >
        <span className={s.biasLead}>
          <span className={s.biasLabel}>Master bias</span>
          <span className={s.biasValue}>
            {score === null ? '—' : score > 0 ? `+${score}` : score < 0 ? `−${-score}` : '0'}
          </span>
        </span>
        <span className={s.meter}>
          <span className={s.track} aria-hidden="true">
            <span className={s.marker} style={{ left: `${position}%` }} />
          </span>
          <span className={s.axis} aria-hidden="true">
            <span>−100</span>
            <span>0</span>
            <span>+100</span>
          </span>
        </span>
        <span className={s.biasSide}>
          <span className={s.biasName}>
            {bias ? (bias.stale ? 'Stale' : sentence(bias.label)) : 'Loading…'}
          </span>
          <span className={s.biasNote}>
            {typeof confidence === 'number' ? `Confidence ${confidence}/10` : ''}
            {dayType && !dayType.stale ? ` · ${dayType.label.toLowerCase()} likely` : ''}
          </span>
        </span>
      </button>
    </header>
  );
}
