import { useEffect, useRef } from 'react';
import { cx } from '$shared/ui/cx';
import { INSTRUMENTS } from '../ai-console-data';
import { HELLA_AGENT, type ChatAgent } from './chat-agent';
import s from './Composer.module.css';

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  busy: boolean;
  symbol: string;
  /** Set only on a new chat: the instrument is fixed once it starts. */
  onSymbol?: ((symbol: string) => void) | undefined;
  large?: boolean;
  focusOnMount?: boolean;
  agent?: ChatAgent;
}

const MAX_CHARS = 500;

/** The message box: grows with its text, Enter sends, Shift+Enter breaks a line. */
export default function Composer({
  value,
  onChange,
  onSend,
  onStop,
  busy,
  symbol,
  onSymbol,
  large = false,
  focusOnMount = false,
  agent = HELLA_AGENT
}: Props) {
  const area = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [value]);

  useEffect(() => {
    if (focusOnMount) area.current?.focus();
  }, [focusOnMount]);

  const canSend = !busy && value.trim().length > 0;

  return (
    <form
      className={cx(s.composer, large && s.large)}
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend();
      }}
    >
      <textarea
        ref={area}
        className={s.input}
        value={value}
        rows={1}
        maxLength={MAX_CHARS}
        placeholder={`${agent.prompt} ${symbol}…`}
        aria-label={`Ask ${agent.name}`}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (canSend) onSend();
          }
        }}
      />
      <div className={s.bar}>
        {onSymbol ? (
          <div className={s.symbols} role="radiogroup" aria-label="Instrument">
            {INSTRUMENTS.map((inst) => (
              <button
                key={inst.symbol}
                type="button"
                role="radio"
                aria-checked={inst.symbol === symbol}
                className={cx(s.symbol, inst.symbol === symbol && s.symbolOn)}
                onClick={() => onSymbol(inst.symbol)}
              >
                {inst.short}
              </button>
            ))}
          </div>
        ) : (
          <span className={s.fixed}>{symbol}</span>
        )}
        <span className={s.spacer} />
        {value.length > MAX_CHARS - 80 ? (
          <span className={s.count}>
            {value.length}/{MAX_CHARS}
          </span>
        ) : null}
        {busy ? (
          <button type="button" className={cx(s.send, s.stop)} onClick={onStop} aria-label="Stop">
            <span className={s.stopIcon} aria-hidden="true" />
          </button>
        ) : (
          <button type="submit" className={s.send} disabled={!canSend} aria-label="Send">
            <span aria-hidden="true">↑</span>
          </button>
        )}
      </div>
    </form>
  );
}
