import type { StryxJournalCall, StryxStyleRecord } from '$contexts/signals/types';

const OUTCOME_WORD: Record<string, string> = {
  target2: 'T2',
  target1: 'T1',
  stop: 'SL',
  not_triggered: 'not triggered',
  expired: 'closed flat'
};

/** One graded call as a short chip label: "T1 +55", "SL -45", "not triggered". */
export function describeOutcome(call: StryxJournalCall): string {
  const word = OUTCOME_WORD[call.outcome ?? ''] ?? call.outcome ?? '';
  const pts = call.outcome_points;
  if (pts == null) return word;
  const sign = pts > 0 ? '+' : '';
  return `${word} ${sign}${Math.round(pts)}`;
}

/** "30d 9/20 won", or null with nothing graded. */
export function recordSummary(records: StryxStyleRecord[]): string | null {
  const graded = records.reduce((n, r) => n + r.graded, 0);
  if (!graded) return null;
  const wins = records.reduce((n, r) => n + r.wins, 0);
  return `30d ${wins}/${graded} won`;
}
