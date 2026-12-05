import type { ReactNode } from 'react';
import { formatScore, scoreTone } from '$contexts/sitt/format';
import type { SittModule } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import s from './ModuleCard.module.css';

interface Props {
  title: string;
  module: SittModule | undefined;
  onOpen: () => void;
  children?: ReactNode;
}

function waitingReason(module: SittModule): string {
  const missing = module.payload.missing;
  return typeof missing === 'string' && missing ? missing : 'Waiting for fresh inputs.';
}

/**
 * One module as a card, always in the same three parts: a title row, a
 * summary (score, label, confidence bar), then the module's own table. The
 * title row opens the detail window, where the formula and raw numbers live.
 */
export default function ModuleCard({ title, module, onOpen, children }: Props) {
  const tone = scoreTone(module?.score ?? null);
  const alerts = module?.alerts.length ?? 0;
  const confidence = module ? Math.round(module.confidence * 100) : 0;
  return (
    <section className={cx(s.card, module?.stale && s.stale)} aria-label={title}>
      <button type="button" className={s.head} onClick={onOpen} title="Open details">
        <h3 className={s.title}>{title}</h3>
        {module?.stale ? <span className={s.badge}>No data</span> : null}
        {alerts > 0 ? (
          <span className={cx(s.badge, s.alert)}>
            {alerts} alert{alerts > 1 ? 's' : ''}
          </span>
        ) : null}
        <span className={s.open} aria-hidden="true">
          Details ›
        </span>
      </button>

      {!module ? <p className={s.empty}>Loading…</p> : null}

      {module?.stale ? <p className={s.waiting}>{waitingReason(module)}</p> : null}

      {module && !module.stale ? (
        <>
          <div className={s.summary}>
            {module.score !== null ? (
              <span className={cx(s.score, s[tone])}>{formatScore(module.score)}</span>
            ) : null}
            <span className={cx(s.label, module.score !== null && s[tone])}>
              {module.label.replaceAll('_', ' ')}
            </span>
          </div>
          <div className={s.confidence} title="Share of the module's inputs that were fresh">
            <span className={s.confidenceText}>Confidence {confidence}%</span>
            <span className={s.confidenceTrack} aria-hidden="true">
              <span className={s.confidenceFill} style={{ width: `${confidence}%` }} />
            </span>
          </div>
          <div className={s.body}>{children}</div>
        </>
      ) : null}
    </section>
  );
}
