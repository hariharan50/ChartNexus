import { beforeEach, describe, expect, it } from 'vitest';
import { parseAnswer, parseCall } from '../../app/lib/contexts/signals/answer-format';
import { listChats as hellaList, newChat } from '../../app/lib/contexts/signals/chat-store';
import {
  clearAllChats,
  listChats,
  saveChat
} from '../../app/lib/contexts/signals/stryx-chat-store';

/** STRYX's [STRYX CALL] template read into a call card, and its own chat store. */

const LIVE = [
  '[STRYX CALL]',
  'Instrument: NIFTY 23100 CE',
  'Entry Style: Breakout',
  'Trigger: Close above 23,080 with call OI unwinding',
  'Entry: 23,085 – 23,095',
  'SL: 23,040',
  'Target 1: 23,160',
  'Target 2: 23,220',
  'Confidence: High',
  'Reasoning: PCR up from 0.9 to 1.1 in 3 candles;',
  'calls at 23,100 shedding 1.2 lakh OI.',
  'Status: LIVE',
  '',
  'Reminder: STRYX calls are educational / paper-trade only — not investment advice.'
].join('\n');

describe('STRYX call parsing', () => {
  it('reads every field, joining a wrapped Reasoning line', () => {
    const blocks = parseAnswer(LIVE);
    expect(blocks[0]).toEqual({
      kind: 'call',
      call: {
        status: 'LIVE',
        instrument: 'NIFTY 23100 CE',
        entryStyle: 'Breakout',
        trigger: 'Close above 23,080 with call OI unwinding',
        entry: '23,085 – 23,095',
        stop: '23,040',
        target1: '23,160',
        target2: '23,220',
        confidence: 'High',
        reasoning: 'PCR up from 0.9 to 1.1 in 3 candles; calls at 23,100 shedding 1.2 lakh OI.',
        direction: null,
        score: null,
        premiumEntry: null,
        premiumStop: null,
        premiumTarget: null,
        gate: null
      }
    });
    expect(blocks[1]?.kind).toBe('disclaimer');
  });

  it("reads '-' as empty and NO TRADE as its status", () => {
    const { call } = parseCall([
      'Instrument: -',
      'Entry: -',
      'SL: —',
      'Reasoning: No edge.',
      'Status: NO TRADE'
    ]);
    expect(call).toMatchObject({ status: 'NO_TRADE', instrument: null, entry: null, stop: null });
  });

  it('downgrades LIVE without a stop to NO TRADE, as the journal does', () => {
    expect(parseCall(['Entry: 23,085', 'Status: LIVE']).call.status).toBe('NO_TRADE');
  });

  it('reads WATCHING, bold keys and a template inside a code fence', () => {
    const blocks = parseAnswer(
      [
        '```',
        '**[STRYX CALL]**',
        '**Instrument:** SENSEX 80000 PE',
        'Status: Watching',
        '```'
      ].join('\n')
    );
    expect(blocks[0]).toMatchObject({
      kind: 'call',
      call: { status: 'WATCHING', instrument: 'SENSEX 80000 PE' }
    });
  });

  it('shows a placeholder while the template is still streaming', () => {
    const half = LIVE.split('\n').slice(0, 5).join('\n');
    expect(parseAnswer(half, true)).toEqual([{ kind: 'callPending' }]);
    expect(parseAnswer(half, false)[0]?.kind).toBe('call');
  });

  it('leaves a plain conversational reply as text', () => {
    expect(parseAnswer('Hey, STRYX here. Ask me to scan NIFTY.')[0]?.kind).toBe('paragraph');
  });
});

describe('stryx-chat-store', () => {
  beforeEach(() => window.localStorage.clear());

  it('keeps STRYX chats apart from Hella chats', () => {
    const chat = {
      ...newChat('NIFTY'),
      messages: [{ id: 'u', role: 'user' as const, text: 'Any setup?' }]
    };
    saveChat('u1', chat);
    expect(listChats('u1').map((c) => c.id)).toEqual([chat.id]);
    expect(hellaList('u1')).toEqual([]);
  });

  it('imports the old one-chat-per-instrument STRYX format, then clears all', () => {
    const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
    window.localStorage.setItem(
      'mc.stryx.chat.u1.SENSEX',
      JSON.stringify({
        day,
        sessionId: 's1',
        messages: [{ id: 'm1', role: 'user', text: 'Is there an edge?' }]
      })
    );
    const [imported] = listChats('u1');
    expect(imported).toMatchObject({
      symbol: 'SENSEX',
      title: 'Is there an edge?',
      sessionId: 's1'
    });
    expect(window.localStorage.getItem('mc.stryx.chat.u1.SENSEX')).toBeNull();
    clearAllChats();
    expect(listChats('u1')).toEqual([]);
  });
});
