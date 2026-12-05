import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { ChatMessage } from '$contexts/signals/types';
import { cx } from '$shared/ui/cx';
import AnswerView from './AnswerView';
import { HELLA_AGENT, type ChatAgent } from './chat-agent';
import s from './Conversation.module.css';

interface Props {
  messages: ChatMessage[];
  busy: boolean;
  /** Re-send a question (hidden on a read-only chat). */
  onAskAgain?: ((question: string) => void) | undefined;
  /** Shown after the last message (e.g. the read-only notice). */
  footer?: ReactNode;
  agent?: ChatAgent;
}

/** Pixels from the bottom still counted as "following" the stream. */
const STICK_PX = 80;

export default function Conversation({
  messages,
  busy,
  onAskAgain,
  footer,
  agent = HELLA_AGENT
}: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const follow = useRef(true);

  // Follow the stream down, unless the reader has scrolled up to read.
  useEffect(() => {
    const el = scroller.current;
    if (el && follow.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  return (
    <div
      ref={scroller}
      className={s.scroller}
      onScroll={(event) => {
        const el = event.currentTarget;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < STICK_PX;
      }}
    >
      <div className={s.column} aria-live="polite" aria-busy={busy}>
        {messages.map((msg, index) =>
          msg.role === 'user' ? (
            <div key={msg.id} className={s.userRow}>
              <div className={s.userBubble}>{msg.text}</div>
            </div>
          ) : (
            <AgentTurn
              key={msg.id}
              msg={msg}
              question={findQuestion(messages, index)}
              busy={busy}
              onAskAgain={onAskAgain}
              agent={agent}
            />
          )
        )}
        {footer}
      </div>
    </div>
  );
}

function findQuestion(messages: ChatMessage[], index: number): string | null {
  for (let i = index - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    if (msg?.role === 'user') return msg.text;
  }
  return null;
}

function AgentTurn({
  msg,
  question,
  busy,
  onAskAgain,
  agent
}: {
  msg: ChatMessage;
  question: string | null;
  busy: boolean;
  onAskAgain?: ((question: string) => void) | undefined;
  agent: ChatAgent;
}) {
  const [copied, setCopied] = useState(false);
  const tools = msg.tools ?? [];
  const skills = msg.skills ?? [];
  const thinking = msg.streaming && msg.text.length === 0;
  const working = tools.some((tool) => !tool.done);

  async function copy() {
    try {
      await navigator.clipboard.writeText(msg.text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard blocked: nothing to do.
    }
  }

  return (
    <article className={s.agentRow} aria-label={`${agent.name}'s answer`}>
      <span className={s.mark} aria-hidden="true">
        {agent.mark}
      </span>
      <div className={s.agentBody}>
        {skills.length > 0 || tools.length > 0 ? (
          <details className={s.tape} open={msg.streaming && working}>
            <summary className={s.tapeSummary}>
              {working ? <span className={s.spinner} aria-hidden="true" /> : null}
              {working ? 'Reading the tape' : 'Read the tape'}
              {tools.length > 0 ? ` · ${tools.length} source${tools.length === 1 ? '' : 's'}` : ''}
            </summary>
            <div className={s.tapeBody}>
              {skills.map((title) => (
                <span key={title} className={s.skill}>
                  {title}
                </span>
              ))}
              {tools.map((tool, index) => (
                <span key={index} className={cx(s.tool, tool.done && s.toolDone)}>
                  <i className={s.toolDot} />
                  {tool.title}
                </span>
              ))}
            </div>
          </details>
        ) : null}

        {thinking ? (
          <div className={s.thinking} role="status">
            <span className={s.dots} aria-hidden="true">
              <i className={s.dot} />
              <i className={s.dot} />
              <i className={s.dot} />
            </span>
            {working || tools.length ? agent.reading : agent.thinking}
          </div>
        ) : (
          <AnswerView text={msg.text} streaming={Boolean(msg.streaming)} />
        )}

        {!msg.streaming && msg.text ? (
          <div className={s.actions}>
            <button type="button" className={s.action} onClick={() => void copy()}>
              {copied ? 'Copied' : 'Copy'}
            </button>
            {onAskAgain && question ? (
              <button
                type="button"
                className={s.action}
                onClick={() => onAskAgain(question)}
                disabled={busy}
              >
                Ask again
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
}
