import { apiFetch } from '$shared/api/client';
import type {
  AgentAvailability,
  AskResponse,
  Guidance,
  GuidanceHistory,
  StryxJournalToday
} from './types';

/** AI Market Guider — decision, factors, history, and the copilot chat. */

export function getGuidance(symbol: string, fetcher?: typeof fetch): Promise<Guidance> {
  return apiFetch<Guidance>({ url: `/signals/${symbol}/guidance`, fetcher });
}

export function getGuidanceHistory(
  symbol: string,
  limit = 50,
  fetcher?: typeof fetch
): Promise<GuidanceHistory> {
  return apiFetch<GuidanceHistory>({
    url: `/signals/${symbol}/history`,
    params: { limit },
    fetcher
  });
}

export function askAgent(symbol: string, question: string): Promise<AskResponse> {
  return apiFetch<AskResponse>({
    url: `/copilot/${symbol}/ask`,
    method: 'POST',
    body: JSON.stringify({ question })
  });
}

/** Whether an LLM is configured — the Agent tab is disabled when not. */
export function getAgentAvailability(fetcher?: typeof fetch): Promise<AgentAvailability> {
  return apiFetch<AgentAvailability>({ url: '/copilot/availability', fetcher });
}

/** Whether an LLM is configured — the STRYX tab is disabled when not. */
export function getStryxAvailability(fetcher?: typeof fetch): Promise<AgentAvailability> {
  return apiFetch<AgentAvailability>({ url: '/stryx/availability', fetcher });
}

/** Today's STRYX calls and the remaining LIVE-call budget for the day. */
export function getStryxJournalToday(
  symbol: string,
  fetcher?: typeof fetch
): Promise<StryxJournalToday> {
  return apiFetch<StryxJournalToday>({ url: `/stryx/${symbol}/journal/today`, fetcher });
}

/**
 * One frame off the agent's Server-Sent Events stream.
 *
 * `session` arrives first and carries the id that threads follow-ups; `token`
 * chunks build the answer; `tool` events say what Hella is doing while she
 * reasons; `done`/`error` close the turn.
 */
export type AgentStreamEvent =
  | { type: 'session'; session_id: string }
  | { type: 'skills'; titles: string[] }
  | { type: 'token'; text: string }
  | { type: 'tool'; status: 'started' | 'finished'; name: string; title?: string }
  | { type: 'done' }
  | { type: 'error'; message: string };

/**
 * One frame off STRYX's SSE stream. Same shape as {@link AgentStreamEvent} but
 * with a `styles` frame (the five-style playbook) in place of `skills`.
 */
export type StryxStreamEvent =
  | { type: 'session'; session_id: string }
  | { type: 'styles'; titles: string[] }
  | { type: 'token'; text: string }
  | { type: 'tool'; status: 'started' | 'finished'; name: string; title?: string }
  | { type: 'done' }
  | { type: 'error'; message: string };

const STREAM_PATH = (symbol: string) => `/api/v1/copilot/${encodeURIComponent(symbol)}/ask/stream`;
const STRYX_STREAM_PATH = (symbol: string) =>
  `/api/v1/stryx/${encodeURIComponent(symbol)}/ask/stream`;
const CSRF_COOKIE = 'cn_csrf';
const CSRF_HEADER = 'X-CSRF-Token';
const REFRESH_PATH = '/api/v1/auth/refresh';

/**
 * POST a question and drive the agent's SSE stream, invoking `onEvent` per
 * frame. Resolves when the stream closes; rejects only on a transport failure
 * (a model error arrives as an `error` event, not a rejection).
 *
 * Uses `fetch` + a stream reader rather than `EventSource`: the endpoint is a
 * POST that needs the CSRF header and the session cookie, neither of which
 * `EventSource` can send. A single silent refresh-and-retry mirrors `apiFetch`,
 * so a 15-minute access token aging out mid-chat doesn't drop the turn.
 */
export function streamAgent(
  symbol: string,
  question: string,
  sessionId: string | null,
  onEvent: (event: AgentStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  return driveSse(STREAM_PATH(symbol), question, sessionId, onEvent, signal);
}

/**
 * Drive STRYX's SSE stream — same transport as {@link streamAgent}, a different
 * endpoint and event vocabulary (`styles` instead of `skills`). STRYX answers
 * with a structured [STRYX CALL].
 */
export function streamStryx(
  symbol: string,
  question: string,
  sessionId: string | null,
  onEvent: (event: StryxStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  return driveSse(STRYX_STREAM_PATH(symbol), question, sessionId, onEvent, signal);
}

/**
 * Shared SSE driver: POST the question, retry once on a 401, then pump the
 * `data:` frames through `onEvent`. Generic over the event union so the copilot
 * and STRYX streams share one implementation.
 */
async function driveSse<E>(
  path: string,
  question: string,
  sessionId: string | null,
  onEvent: (event: E) => void,
  signal?: AbortSignal
): Promise<void> {
  const body = JSON.stringify({ question, session_id: sessionId });

  let response = await reach(path, body, signal);
  if (response.status === 401) {
    const refreshed = await refreshOnce();
    if (refreshed) response = await reach(path, body, signal);
  }
  if (!response.ok || !response.body) {
    throw new AgentStreamError(await failureMessage(response), response.status);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  // SSE frames are separated by a blank line; a frame's payload is its `data:`
  // lines. We only emit whole frames, holding any partial tail in `buffer`.
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const payload = frame
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trim())
        .join('');
      if (payload) {
        try {
          onEvent(JSON.parse(payload) as E);
        } catch {
          // A malformed frame is not worth killing the turn — skip it.
        }
      }
      boundary = buffer.indexOf('\n\n');
    }
  }
}

/**
 * A stream that failed before any answer: the message says what to do about it.
 * `status` is 0 when the server could not be reached at all.
 */
export class AgentStreamError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'AgentStreamError';
    this.status = status;
  }
}

export const SERVER_OFFLINE_MESSAGE =
  "The ChartNexus server isn't responding. Start the backend (port 8000) and try again.";

/** `postStream`, with a network failure turned into an {@link AgentStreamError}. */
async function reach(path: string, body: string, signal?: AbortSignal): Promise<Response> {
  try {
    return await postStream(path, body, signal);
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new AgentStreamError(SERVER_OFFLINE_MESSAGE, 0);
  }
}

/**
 * What to tell the user about a failed response. The API's own `detail` wins
 * (it already explains "connect your broker" or "no model configured"); a bare
 * gateway error means the dev proxy or nginx could not reach the backend.
 */
export async function failureMessage(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === 'string' && payload.detail.trim()) return payload.detail;
  } catch {
    // Not JSON: a proxy page or an empty body. Fall through to the status.
  }
  switch (response.status) {
    case 401:
      return 'You have been signed out. Sign in again, then ask.';
    case 502:
    case 504:
      return SERVER_OFFLINE_MESSAGE;
    case 503:
      return 'The server is starting up or busy. Try again in a moment.';
    default:
      return `The server returned an error (${response.status}). Try again.`;
  }
}

function postStream(path: string, body: string, signal?: AbortSignal): Promise<Response> {
  const headers = new Headers({
    'content-type': 'application/json',
    accept: 'text/event-stream'
  });
  const token = readCookie(CSRF_COOKIE);
  if (token) headers.set(CSRF_HEADER, token);
  const init: RequestInit = { method: 'POST', headers, body, credentials: 'include' };
  // Assign only when present — `exactOptionalPropertyTypes` rejects
  // `signal: undefined` against the DOM's `AbortSignal | null`.
  if (signal) init.signal = signal;
  return fetch(path, init);
}

async function refreshOnce(): Promise<boolean> {
  if (typeof document === 'undefined') return false;
  try {
    const res = await fetch(REFRESH_PATH, {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'application/json' },
      body: '{}',
      credentials: 'include'
    });
    return res.ok;
  } catch {
    return false;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(
    new RegExp(`(?:^|;\\s*)${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}=([^;]*)`)
  );
  return match?.[1] ? decodeURIComponent(match[1]) : null;
}
