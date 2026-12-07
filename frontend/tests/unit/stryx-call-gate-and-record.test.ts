import { describe, expect, it } from 'vitest';
import { parseAnswer } from '$contexts/signals/answer-format';
import {
  describeOutcome,
  recordSummary
} from '../../app/routes/terminal/ai-console/stryx/call-record';

const CALL = [
  '[STRYX CALL]',
  'Instrument: NIFTY 25750 PE',
  'Direction: SHORT (PE)',
  'Entry Style: Breakout',
  'Score: 7.5/10',
  'Entry: 25,740 - 25,750',
  'SL: 25,790',
  'Target 1: 25,690',
  'Premium Entry: 95',
  'Premium SL: 72',
  'Premium Target: 125',
  'Confidence: High',
  'Reasoning: puts unwinding.',
  'Status: LIVE'
].join('\n');

function callOf(text: string) {
  const block = parseAnswer(text).find((b) => b.kind === 'call');
  if (!block || block.kind !== 'call') throw new Error('no call block');
  return block.call;
}

describe('STRYX call card fields', () => {
  it('reads direction, score and premiums', () => {
    const call = callOf(CALL);
    expect(call.status).toBe('LIVE');
    expect(call.direction).toBe('SHORT (PE)');
    expect(call.score).toBe('7.5/10');
    expect([call.premiumEntry, call.premiumStop, call.premiumTarget]).toEqual(['95', '72', '125']);
    expect(call.gate).toBeNull();
  });

  it('honours the server gate: the last Status wins', () => {
    const gated =
      CALL +
      '\n\nGate: confluence 5.5/10 for PE (short) is below 7. Downgraded to WATCHING: this is not a LIVE call and does not use the daily budget.\nStatus: WATCHING';
    const blocks = parseAnswer(gated);
    const call = callOf(gated);
    expect(call.status).toBe('WATCHING');
    expect(call.gate).toBe('confluence 5.5/10 for PE (short) is below 7');
    // The gate lines are folded into the card, not left as loose text.
    expect(blocks.filter((b) => b.kind === 'paragraph')).toHaveLength(0);
  });
});

describe('STRYX results chip', () => {
  const base = {
    created_at: '',
    instrument: 'NIFTY 25750 CE',
    entry_style: 'Breakout',
    status: 'LIVE' as const,
    entry: null,
    stop: null,
    target1: null,
    target2: null,
    confidence: null,
    reasoning: null
  };

  it('labels outcomes with signed points', () => {
    expect(describeOutcome({ ...base, outcome: 'target1', outcome_points: 55.2 })).toBe('T1 +55');
    expect(describeOutcome({ ...base, outcome: 'stop', outcome_points: -45 })).toBe('SL -45');
    expect(describeOutcome({ ...base, outcome: 'not_triggered', outcome_points: null })).toBe(
      'not triggered'
    );
  });

  it('sums the 30-day record', () => {
    expect(recordSummary([])).toBeNull();
    expect(
      recordSummary([
        { style: 'Breakout', graded: 10, wins: 7, win_rate: 0.7, avg_points: 26, weak: false },
        { style: 'Early', graded: 10, wins: 2, win_rate: 0.2, avg_points: -14, weak: true }
      ])
    ).toBe('30d 9/20 won');
  });
});
