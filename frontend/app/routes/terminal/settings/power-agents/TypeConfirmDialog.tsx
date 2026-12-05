import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import Button from '$shared/ui/Button';
import d from './TypeConfirmDialog.module.css';

interface Props {
  title: string;
  /** What switching on will do, in a sentence or two. */
  children: ReactNode;
  /** The exact word the user must type, e.g. "CONFIRM". Case-sensitive. */
  word: string;
  confirmLabel: string;
  busy: boolean;
  error: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * A modal that unlocks its confirm button only once the user has typed
 * ``word`` exactly. Used before a setting that spends the user's tokens on a
 * schedule, so it can't be switched on by a stray click.
 */
export default function TypeConfirmDialog({
  title,
  children,
  word,
  confirmLabel,
  busy,
  error,
  onConfirm,
  onCancel
}: Props) {
  const [typed, setTyped] = useState('');
  const titleId = useId();
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const matches = typed === word;

  // Focus the field, close on Escape (not while saving), and lock the page
  // behind so it does not scroll under the dialog.
  useEffect(() => {
    input.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) onCancel();
    };
    document.addEventListener('keydown', onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = previous;
    };
  }, [busy, onCancel]);

  return (
    <div className={d.overlay}>
      <button
        type="button"
        className={d.backdrop}
        aria-label="Cancel"
        tabIndex={-1}
        onClick={busy ? undefined : onCancel}
      />
      <form
        className={d.dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onSubmit={(event) => {
          event.preventDefault();
          if (matches && !busy) onConfirm();
        }}
      >
        <h2 id={titleId} className={d.title}>
          {title}
        </h2>
        <div className={d.body}>{children}</div>

        <label htmlFor={inputId} className={d.label}>
          Type <code className={d.word}>{word}</code> to switch it on
        </label>
        <input
          id={inputId}
          ref={input}
          className={d.input}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          disabled={busy}
          aria-invalid={typed.length > 0 && !matches}
        />
        {typed.length > 0 && !matches ? (
          <p className={d.hint}>Type the word exactly, in capitals.</p>
        ) : null}
        {error ? <p className={d.error}>Couldn&apos;t save that just now. Try again.</p> : null}

        <div className={d.actions}>
          <Button variant="secondary" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" disabled={!matches} loading={busy}>
            {confirmLabel}
          </Button>
        </div>
      </form>
    </div>
  );
}
