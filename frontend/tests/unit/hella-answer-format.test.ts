import { describe, expect, it } from 'vitest';
import { parseAnswer, parseInline, parseTrade } from '../../app/lib/contexts/signals/answer-format';

/** Hella's answers: the markdown subset the persona asks for, and the trade block. */

const TRADE = [
  '**NIFTY leans bullish above 25,700.**',
  '',
  '```trade',
  'bias: BUY',
  'conviction: Medium',
  'instrument: NIFTY',
  'entry: 25,720 – 25,740',
  'stop: 25,640',
  'target: 25,850',
  'target2: —',
  'risk_reward: 1 : 1.6',
  'contract: NIFTY 25750 CE · 8 Dec',
  'timeframe: Intraday',
  '```',
  '',
  '### Why',
  '- PCR 1.18, puts building at 25,700',
  '- Price above VWAP',
  '',
  '### What would invalidate it',
  '1. A 15-minute close below 25,640',
  '',
  'A gentle reminder: this is educational market analysis, not investment advice.'
].join('\n');

describe('parseAnswer', () => {
  it('turns a trade answer into a card, sections and a disclaimer', () => {
    const blocks = parseAnswer(TRADE);
    expect(blocks.map((b) => b.kind)).toEqual([
      'paragraph',
      'trade',
      'heading',
      'list',
      'heading',
      'list',
      'disclaimer'
    ]);
    const trade = blocks[1];
    expect(trade?.kind === 'trade' && trade.idea).toMatchObject({
      bias: 'BUY',
      conviction: 'Medium',
      entry: '25,720 – 25,740',
      stop: '25,640',
      target: '25,850',
      target2: null,
      riskReward: '1 : 1.6',
      contract: 'NIFTY 25750 CE · 8 Dec',
      timeframe: 'Intraday'
    });
    const ordered = blocks[5];
    expect(ordered?.kind === 'list' && ordered.ordered).toBe(true);
  });

  it('shows a placeholder for a trade block still streaming in', () => {
    const half = '```trade\nbias: SELL\nentry: 25,';
    expect(parseAnswer(half, true).map((b) => b.kind)).toEqual(['tradePending']);
  });

  it('falls back to a code block when the trade block has no valid bias', () => {
    const blocks = parseAnswer('```trade\nbias: MAYBE\nentry: 1\n```');
    expect(blocks).toEqual([{ kind: 'code', text: 'bias: MAYBE\nentry: 1' }]);
  });

  it('reads a markdown table', () => {
    const blocks = parseAnswer(
      '| Level | Role |\n|---|---|\n| 25,700 | Support |\n| 25,850 | Resistance |'
    );
    expect(blocks).toHaveLength(1);
    const table = blocks[0];
    expect(table?.kind).toBe('table');
    if (table?.kind === 'table') {
      expect(table.head).toHaveLength(2);
      expect(table.rows).toHaveLength(2);
    }
  });

  it('reads headings, quotes and rules', () => {
    const kinds = parseAnswer('# Title\n> a quote\n---\nplain text').map((b) => b.kind);
    expect(kinds).toEqual(['heading', 'quote', 'rule', 'paragraph']);
  });

  it('still renders an older plain answer as paragraphs and bullets', () => {
    const kinds = parseAnswer('Hi there.\n\n- one\n- two').map((b) => b.kind);
    expect(kinds).toEqual(['paragraph', 'list']);
  });
});

describe('parseInline', () => {
  it('keeps bold, italic and code', () => {
    expect(parseInline('**a** and *b* and `c`')).toEqual([
      { kind: 'strong', text: 'a' },
      { kind: 'text', text: ' and ' },
      { kind: 'em', text: 'b' },
      { kind: 'text', text: ' and ' },
      { kind: 'code', text: 'c' }
    ]);
  });

  it('links http(s) only', () => {
    expect(parseInline('[NSE](https://www.nseindia.com)')).toEqual([
      { kind: 'link', text: 'NSE', href: 'https://www.nseindia.com/' }
    ]);
    expect(parseInline('[x](javascript:alert(1))').some((p) => p.kind === 'link')).toBe(false);
  });
});

describe('parseTrade', () => {
  it('reads HOLD with empty levels', () => {
    expect(parseTrade('bias: HOLD\nentry: —\nstop: —\ntarget: —')).toMatchObject({
      bias: 'HOLD',
      entry: null,
      stop: null,
      target: null
    });
  });

  it('accepts friendly key spellings and bold values', () => {
    expect(parseTrade('Bias: **sell** (high)\nStop loss: 25,900\nTarget 1: 25,600')).toMatchObject({
      bias: 'SELL',
      stop: '25,900',
      target: '25,600'
    });
  });
});
