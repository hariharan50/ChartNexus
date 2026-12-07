import { useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';
import { streamStryx } from '$contexts/signals/api';
import { useStryxAvailabilityQuery, useStryxJournalTodayQuery } from '$contexts/signals/queries';
import { stryxChats } from '$contexts/signals/stryx-chat-store';
import { useUser } from '$contexts/identity/use-session';
import { cx } from '$shared/ui/cx';
import { INSTRUMENTS } from '../ai-console-data';
import ChatApp, { type ChatStream } from '../agent/ChatApp';
import { STRYX_AGENT } from '../agent/chat-agent';
import { describeOutcome, recordSummary } from './call-record';
import s from './route.module.css';
import type { Route } from './+types/route';

export const meta: Route.MetaFunction = () => [{ title: 'STRYX · Trade Calls · ChartNexus' }];

/** STRYX-flavoured prompts: it hunts setups, it doesn't explain the tape. */
const SUGGESTIONS = [
  'Any setup right now?',
  "Where's the breakout?",
  'Is there an edge?',
  'Scan the OI flow'
] as const;

/** STRYX's stream in the shared chat's vocabulary: its `styles` frame is the skills line. */
const stream: ChatStream = (symbol, question, sessionId, onEvent, signal) =>
  streamStryx(
    symbol,
    question,
    sessionId,
    (event) => onEvent(event.type === 'styles' ? { type: 'skills', titles: event.titles } : event),
    signal
  );

export default function StryxAgent() {
  const user = useUser();
  const userId = user?.id ?? 'anon';
  const queryClient = useQueryClient();
  // STRYX is LLM-only: with no key configured, show a notice instead of a chat
  // that could only ever fail.
  const availability = useStryxAvailabilityQuery();
  // A turn may have logged a LIVE call: refresh that instrument's budget. A
  // broker can also lapse mid-session (Kite at 06:00 IST): recheck it too.
  const onTurnEnd = useCallback(
    (symbol: string) => {
      void queryClient.invalidateQueries({ queryKey: ['stryx', 'journal', symbol] });
      void queryClient.invalidateQueries({ queryKey: ['stryx', 'availability'] });
    },
    [queryClient]
  );

  return (
    <ChatApp
      key={userId}
      userId={userId}
      name={user?.display_name ?? ''}
      agent={STRYX_AGENT}
      info="stryx"
      subtitle="Trade calls · entry, stop, target, conviction"
      intro="STRYX hunts the setup: entry, stop, target, conviction. It calls NO TRADE just as fast when there's no edge."
      suggestions={SUGGESTIONS}
      store={stryxChats}
      stream={stream}
      offline={availability.data?.available === false}
      liveData={availability.data?.live_data !== false}
      initialSymbol={INSTRUMENTS[0].symbol}
      topExtra={(symbol) => (
        <>
          <CallBudget symbol={symbol} />
          <CallRecord symbol={symbol} />
        </>
      )}
      onTurnEnd={onTurnEnd}
    />
  );
}

/** The day's LIVE-call budget for one instrument. */
function CallBudget({ symbol }: { symbol: string }) {
  const journal = useStryxJournalTodayQuery(symbol);
  const remaining = journal.data?.remaining;
  if (remaining == null) return null;
  const cap = journal.data?.cap ?? 2;
  return (
    <span
      className={cx(s.budget, remaining === 0 && s.budgetSpent)}
      title={`LIVE calls STRYX can still issue today on ${symbol}`}
    >
      {symbol} · {remaining}/{cap} LIVE calls left
    </span>
  );
}

/** Today's graded LIVE calls and STRYX's 30-day record, from the journal. */
function CallRecord({ symbol }: { symbol: string }) {
  const journal = useStryxJournalTodayQuery(symbol);
  const data = journal.data;
  if (!data) return null;
  const today = data.calls
    .filter((call) => call.status === 'LIVE' && call.outcome)
    .map(describeOutcome);
  const summary = recordSummary(data.track_record ?? []);
  if (!today.length && !summary) return null;
  const detail = (data.track_record ?? [])
    .map((r) => `${r.style}: ${r.wins}/${r.graded} won${r.weak ? ' (weak)' : ''}`)
    .join('\n');
  return (
    <span className={s.budget} title={detail || 'Graded LIVE calls today'}>
      {[today.length ? `Today ${today.join(' · ')}` : null, summary].filter(Boolean).join(' · ')}
    </span>
  );
}
