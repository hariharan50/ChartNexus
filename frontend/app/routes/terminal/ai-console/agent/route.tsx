import { useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { streamAgent } from '$contexts/signals/api';
import { hellaChats } from '$contexts/signals/chat-store';
import { useAgentAvailabilityQuery } from '$contexts/signals/queries';
import { useUser } from '$contexts/identity/use-session';
import { INSTRUMENTS, SUGGESTIONS } from '../ai-console-data';
import ChatApp from './ChatApp';
import { HELLA_AGENT } from './chat-agent';
import type { Route } from './+types/route';

export const meta: Route.MetaFunction = () => [
  { title: 'Hella · Hella Analysis Agent · ChartNexus' }
];

export default function AiAnalysisAgent() {
  const user = useUser();
  // Market Analysis links here with `?symbol=NIFTY&q=…`: open a new chat on
  // that instrument with the question typed in, but leave sending it to the user.
  const [params] = useSearchParams();
  const linked = INSTRUMENTS.find((inst) => inst.symbol === params.get('symbol')?.toUpperCase());
  // The console is LLM-only: with no key configured, say so instead of a chat
  // that could only ever fail.
  const availability = useAgentAvailabilityQuery();
  // Keyed by user: a different signed-in user starts from their own chats.
  const userId = user?.id ?? 'anon';
  const queryClient = useQueryClient();
  return (
    <ChatApp
      key={userId}
      userId={userId}
      name={user?.display_name ?? ''}
      agent={HELLA_AGENT}
      info="hella"
      subtitle="Soft-spoken guide · AI Console"
      intro="Ask Hella about the trend, the option flow, your levels, or a trade idea. She reads the live market before she answers."
      suggestions={SUGGESTIONS}
      store={hellaChats}
      stream={streamAgent}
      offline={availability.data?.available === false}
      liveData={availability.data?.live_data !== false}
      // A broker can lapse mid-session (Kite at 06:00 IST): recheck after each turn.
      onTurnEnd={() =>
        void queryClient.invalidateQueries({ queryKey: ['copilot', 'availability'] })
      }
      initialSymbol={linked?.symbol ?? INSTRUMENTS[0].symbol}
      initialInput={params.get('q') ?? ''}
    />
  );
}
