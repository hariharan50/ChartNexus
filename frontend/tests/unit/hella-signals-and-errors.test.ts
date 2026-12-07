import { describe, expect, it } from 'vitest';
import { parseTrade } from '../../app/lib/contexts/signals/answer-format';
import { failureMessage, SERVER_OFFLINE_MESSAGE } from '../../app/lib/contexts/signals/api';

describe('parseTrade: direct signals', () => {
  it('reads NO TRADE in its usual spellings', () => {
    for (const bias of ['NO TRADE', 'No trade', 'no_trade', 'NO-TRADE (signals conflict)']) {
      expect(parseTrade(`bias: ${bias}\nentry: —`)?.bias).toBe('NO_TRADE');
    }
  });

  it('reads confidence, premiums, cancel condition and data time', () => {
    const idea = parseTrade(
      [
        'bias: BUY',
        'conviction: Medium',
        'confidence: 6/10',
        'contract: NIFTY 25800 PE · 8 Dec',
        'premium_entry: 95',
        'premium_stop: 70',
        'premium_target: 140',
        'cancel_if: 5-min close above 25,935',
        'as_of: 14:05 IST · live'
      ].join('\n')
    );
    expect(idea).toMatchObject({
      bias: 'BUY',
      confidence: '6/10',
      premiumEntry: '95',
      premiumStop: '70',
      premiumTarget: '140',
      cancelIf: '5-min close above 25,935',
      asOf: '14:05 IST · live'
    });
  });

  it('still refuses a block with no valid bias', () => {
    expect(parseTrade('bias: MAYBE')).toBeNull();
  });
});

describe('failureMessage', () => {
  const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), {
      status,
      headers: { 'content-type': 'application/json' }
    });

  it("prefers the API's own detail", async () => {
    const message = await failureMessage(json(409, { detail: 'Connect your broker.' }));
    expect(message).toBe('Connect your broker.');
  });

  it('reads a bare gateway error as the backend being down', async () => {
    expect(await failureMessage(new Response('Bad Gateway', { status: 502 }))).toBe(
      SERVER_OFFLINE_MESSAGE
    );
    expect(await failureMessage(new Response('', { status: 504 }))).toBe(SERVER_OFFLINE_MESSAGE);
  });

  it('names sign-out, busy and other statuses', async () => {
    expect(await failureMessage(new Response('', { status: 401 }))).toMatch(/signed out/);
    expect(await failureMessage(new Response('', { status: 503 }))).toMatch(/starting up/);
    expect(await failureMessage(new Response('', { status: 500 }))).toMatch(/\(500\)/);
  });
});
