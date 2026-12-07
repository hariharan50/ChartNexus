import { useEffect, useRef, useState, type MutableRefObject, type ReactNode } from 'react';
import { Link } from 'react-router';
import { AgentStreamError, type AgentStreamEvent } from '$contexts/signals/api';
import { isReadOnly, newChat, titleFrom, uid, type ChatStore } from '$contexts/signals/chat-store';
import type { ChatMessage, ChatTool, HellaChat } from '$contexts/signals/types';
import AgentInfoWindow from '../components/AgentInfoWindow';
import type { ChatAgent } from './chat-agent';
import ChatSidebar from './ChatSidebar';
import Composer from './Composer';
import Conversation from './Conversation';
import s from './route.module.css';

/** The agent's SSE stream, in Hella's event vocabulary. */
export type ChatStream = (
  symbol: string,
  question: string,
  sessionId: string | null,
  onEvent: (event: AgentStreamEvent) => void,
  signal: AbortSignal
) => Promise<void>;

export interface ChatAppProps {
  userId: string;
  /** The signed-in user's display name, for the greeting. */
  name: string;
  agent: ChatAgent;
  /** Which About window the ⓘ button opens. */
  info: 'hella' | 'stryx';
  /** The line beside the title on a new chat. */
  subtitle: string;
  /** The line under the greeting on a new chat. */
  intro: string;
  suggestions: readonly string[];
  store: ChatStore;
  stream: ChatStream;
  /** True when the agent has no LLM key: show the offline notice. */
  offline: boolean;
  /** False when the user's broker isn't live: no new questions, a "connect" notice. */
  liveData?: boolean;
  initialSymbol: string;
  initialInput?: string;
  /** Extra top-bar content for the open chat's instrument (STRYX's call budget). */
  topExtra?: (symbol: string) => ReactNode;
  /** Called after each turn settles. */
  onTurnEnd?: (symbol: string) => void;
}

/** "Good morning, Hari" in IST, on the user's first name. */
function greeting(name: string, now: Date = new Date()): string {
  const hour = Number(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Kolkata',
      hour: '2-digit',
      hour12: false
    }).format(now)
  );
  const part = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const first = name.trim().split(/\s+/)[0];
  return first ? `${part}, ${first}` : part;
}

function shortDay(day: string): string {
  return new Intl.DateTimeFormat('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC'
  }).format(new Date(`${day}T00:00:00Z`));
}

/** A chat app (sidebar, conversation, composer) for one agent. */
export default function ChatApp({
  userId,
  name,
  agent,
  info,
  subtitle,
  intro,
  suggestions,
  store,
  stream,
  offline,
  liveData = true,
  initialSymbol,
  initialInput = '',
  topExtra,
  onTurnEnd
}: ChatAppProps) {
  const [chats, setChats] = useState<HellaChat[]>(() => store.listChats(userId));
  const [chat, setChat] = useState<HellaChat>(() => newChat(initialSymbol));
  const [input, setInput] = useState(() => initialInput.slice(0, 500));
  const [busy, setBusy] = useState(false);
  const [infoOpen, setInfoOpen] = useState(false);
  const [drawer, setDrawer] = useState(false);
  // Refs, not state: read inside the stream closure without re-running it.
  const sessionRef = useRef<string | null>(chat.sessionId);
  const abortRef = useRef<AbortController | null>(null);

  const readOnly = isReadOnly(chat);
  const started = chat.messages.length > 0;

  // Persist once a turn settles (not per streamed token).
  useEffect(() => {
    if (!busy && chat.messages.length > 0) setChats(store.saveChat(userId, chat));
  }, [busy, chat, userId, store]);

  // Abandon an in-flight answer when the page unmounts.
  useEffect(() => () => abortRef.current?.abort(), []);

  function patch(id: string, change: (msg: ChatMessage) => ChatMessage) {
    setChat((prev) => ({
      ...prev,
      messages: prev.messages.map((msg) => (msg.id === id ? change(msg) : msg))
    }));
  }

  function setSession(sessionId: string) {
    sessionRef.current = sessionId;
    setChat((prev) => ({ ...prev, sessionId }));
  }

  async function submit(question: string) {
    const trimmed = question.trim();
    if (!trimmed || busy || readOnly) return;
    setInput('');
    setBusy(true);
    const controller = new AbortController();
    abortRef.current = controller;

    const agentId = uid('m');
    setChat((prev) => ({
      ...prev,
      title: prev.messages.length === 0 ? titleFrom(trimmed) : prev.title,
      updatedAt: Date.now(),
      messages: [
        ...prev.messages,
        { id: uid('m'), role: 'user', text: trimmed },
        { id: agentId, role: 'agent', text: '', tools: [], streaming: true }
      ]
    }));

    try {
      await stream(
        chat.symbol,
        trimmed,
        sessionRef.current,
        (event) => applyEvent(agentId, event, patch, sessionRef, setSession),
        controller.signal
      );
    } catch (error) {
      patch(agentId, (msg) => ({
        ...msg,
        text:
          msg.text ||
          (controller.signal.aborted
            ? '*Stopped.*'
            : error instanceof AgentStreamError
              ? error.message
              : `Sorry — I could not reach ${agent.name} just now. Please try again.`),
        streaming: false
      }));
    } finally {
      // A stream that closed without a `done`/`error` frame still ends the turn.
      patch(agentId, (msg) => ({
        ...msg,
        text: msg.text || (controller.signal.aborted ? '*Stopped.*' : msg.text),
        tools: (msg.tools ?? []).map((tool) => ({ ...tool, done: true })),
        streaming: false
      }));
      abortRef.current = null;
      setBusy(false);
      onTurnEnd?.(chat.symbol);
    }
  }

  function startNew(symbol: string = chat.symbol) {
    if (busy) return;
    const fresh = newChat(symbol);
    sessionRef.current = null;
    setChat(fresh);
    setInput('');
    setDrawer(false);
  }

  function open(id: string) {
    if (busy) return;
    const found = chats.find((c) => c.id === id);
    if (!found) return;
    sessionRef.current = found.sessionId;
    setChat(found);
    setInput('');
    setDrawer(false);
  }

  function remove(id: string) {
    setChats(store.deleteChat(userId, id));
    if (id === chat.id) startNew();
  }

  const composer = (
    <Composer
      value={input}
      onChange={setInput}
      onSend={() => void submit(input)}
      onStop={() => abortRef.current?.abort()}
      busy={busy}
      symbol={chat.symbol}
      onSymbol={started ? undefined : (symbol) => setChat((prev) => ({ ...prev, symbol }))}
      large={!started}
      focusOnMount={!started}
      agent={agent}
    />
  );

  return (
    <div className={s.app}>
      {infoOpen ? <AgentInfoWindow agent={info} onClose={() => setInfoOpen(false)} /> : null}

      <ChatSidebar
        chats={chats}
        activeId={started ? chat.id : null}
        busy={busy}
        open={drawer}
        onNew={() => startNew()}
        onOpen={open}
        onDelete={remove}
        onInfo={() => setInfoOpen(true)}
        onClose={() => setDrawer(false)}
        agent={agent}
      />
      {drawer ? (
        <button
          type="button"
          className={s.scrim}
          aria-label="Close chats"
          onClick={() => setDrawer(false)}
        />
      ) : null}

      <section className={s.main}>
        <header className={s.topbar}>
          <button
            type="button"
            className={s.menu}
            onClick={() => setDrawer(true)}
            aria-label="Show chats"
          >
            ☰
          </button>
          <h1 className={s.title}>{started ? chat.title : agent.name}</h1>
          {started ? <span className={s.tag}>{chat.symbol}</span> : null}
          <span className={s.topSpacer} />
          {topExtra?.(chat.symbol)}
          {started ? (
            <button type="button" className={s.topNew} onClick={() => startNew()} disabled={busy}>
              + New chat
            </button>
          ) : (
            <span className={s.topSub}>{subtitle}</span>
          )}
        </header>

        {offline ? (
          <div className={s.empty}>
            <span className={s.bigMark} aria-hidden="true">
              {agent.mark}
            </span>
            <h2 className={s.greeting}>{agent.name} is offline</h2>
            <p className={s.emptyText}>
              {agent.name} runs on your own LLM key. Add one in{' '}
              <Link to="/settings/ai">Settings → AI</Link>, then reload.
            </p>
          </div>
        ) : !liveData && !started ? (
          <div className={s.empty}>
            <span className={s.bigMark} aria-hidden="true">
              {agent.mark}
            </span>
            <h2 className={s.greeting}>Connect your broker for live data</h2>
            <NoLiveData agent={agent.name} />
          </div>
        ) : !started ? (
          <div className={s.empty}>
            <span className={s.bigMark} aria-hidden="true">
              {agent.mark}
            </span>
            <h2 className={s.greeting}>{greeting(name)}</h2>
            <p className={s.emptyText}>{intro}</p>
            <div className={s.emptyComposer}>{composer}</div>
            <div className={s.starters}>
              {suggestions.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className={s.starter}
                  disabled={busy}
                  onClick={() => void submit(suggestion)}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <Conversation
              messages={chat.messages}
              busy={busy}
              onAskAgain={readOnly || !liveData ? undefined : (question) => void submit(question)}
              agent={agent}
              footer={
                readOnly ? (
                  <div className={s.readOnly}>
                    <p className={s.readOnlyText}>
                      This chat is from {shortDay(chat.day)}. {agent.name}&apos;s memory of it has
                      expired, so it can&apos;t continue.
                    </p>
                    <button
                      type="button"
                      className={s.readOnlyBtn}
                      onClick={() => startNew(chat.symbol)}
                    >
                      Start a new chat
                    </button>
                  </div>
                ) : !liveData ? (
                  <div className={s.readOnly}>
                    <NoLiveData agent={agent.name} />
                  </div>
                ) : null
              }
            />
            {readOnly || !liveData ? null : (
              <div className={s.dock}>
                <div className={s.dockInner}>{composer}</div>
              </div>
            )}
          </>
        )}

        <p className={s.disclaimer}>
          {agent.name} is AI and can make mistakes. Educational analysis, not investment advice.
        </p>
      </section>
    </div>
  );
}

/** Why the agent won't answer without a live broker, and where to fix it. */
function NoLiveData({ agent }: { agent: string }) {
  return (
    <p className={s.emptyText}>
      {agent} reads only live prices. Your Kite or FYERS broker isn&apos;t connected, or the Kite
      login lapsed at 06:00 IST. Simulated prices would give levels that look real but aren&apos;t.
      Connect in <Link to="/settings/broker">Settings → Broker</Link>, then come back.
    </p>
  );
}

/** Apply one stream frame to the in-flight agent message. */
function applyEvent(
  agentId: string,
  event: AgentStreamEvent,
  patch: (id: string, change: (msg: ChatMessage) => ChatMessage) => void,
  sessionRef: MutableRefObject<string | null>,
  setSession: (sessionId: string) => void
) {
  switch (event.type) {
    case 'session':
      if (sessionRef.current !== event.session_id) setSession(event.session_id);
      break;
    case 'skills':
      patch(agentId, (msg) => ({ ...msg, skills: event.titles }));
      break;
    case 'token':
      patch(agentId, (msg) => ({ ...msg, text: msg.text + event.text }));
      break;
    case 'tool':
      patch(agentId, (msg) => ({ ...msg, tools: applyTool(msg.tools ?? [], event) }));
      break;
    case 'done':
      patch(agentId, (msg) => ({ ...msg, streaming: false }));
      break;
    case 'error':
      // Keep whatever already streamed: the error replaces the answer only when
      // the turn produced nothing at all.
      patch(agentId, (msg) => ({ ...msg, text: msg.text || event.message, streaming: false }));
      break;
  }
}

function applyTool(
  tools: ChatTool[],
  event: Extract<AgentStreamEvent, { type: 'tool' }>
): ChatTool[] {
  if (event.status === 'started') {
    return [...tools, { name: event.name, title: event.title ?? 'Working', done: false }];
  }
  // Mark the most recent open chip for this tool as finished.
  let marked = false;
  return [...tools].reverse().reduce<ChatTool[]>((acc, tool) => {
    if (!marked && tool.name === event.name && !tool.done) {
      marked = true;
      acc.unshift({ ...tool, done: true });
    } else {
      acc.unshift(tool);
    }
    return acc;
  }, []);
}
