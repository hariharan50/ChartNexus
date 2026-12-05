import { useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router';
import { useHuginEnrollmentQuery, useSetHuginEnrollmentMutation } from '$contexts/hugin/queries';
import {
  useMme100AvailabilityQuery,
  useMme100EnrollmentQuery,
  useSetMme100EnrollmentMutation
} from '$contexts/mme100/queries';
import { useReportEnrollmentQuery, useSetReportEnrollmentMutation } from '$contexts/report/queries';
import Button from '$shared/ui/Button';
import { cx } from '$shared/ui/cx';
import s from './route.module.css';
import TypeConfirmDialog from './TypeConfirmDialog';
import type { Route } from './+types/route';

export const meta: Route.MetaFunction = () => [{ title: 'Power AI Agents · ChartNexus' }];

/**
 * One settings page for the autonomous, token-heavy agents. HUGIN and MME100 both
 * run on their own schedule in the background — they spend the owner's LLM tokens
 * whether or not anyone is looking — so they share this "power agent" home and its
 * cost framing, rather than a tab each. On-demand chat (HELLA/STRYX and the MME100
 * chat) has no automation and stays out of here.
 */
export default function SettingsPowerAgents() {
  // Both agents run on the one LLM key, so a single availability check drives the
  // shared "no key" warning; each card owns its own enrollment.
  const availability = useMme100AvailabilityQuery();
  const hasKey = availability.data?.available ?? false;

  return (
    <div className={s.wrap}>
      <header className={s.head}>
        <h1 className={s.title}>Power AI Agents</h1>
        <p className={s.sub}>
          These agents work on their own in the background — they read the market and call your LLM
          on a schedule, not just when you ask. Because they use noticeably more tokens than the
          on-demand chat, each is <strong>off by default</strong>; switch on only the automation you
          want.
        </p>
      </header>

      <div className={s.callout}>
        <strong>They run on your own AI tokens.</strong> While on, each makes LLM calls (and, for
        MME100, web searches) on its schedule, per instrument, whether or not you&apos;re looking.
      </div>

      {!hasKey ? (
        <p className={s.keyWarn}>
          You have no LLM key configured, so these agents can&apos;t run yet even when on. Add one
          in <Link to="/settings/ai">AI Settings</Link> first.
        </p>
      ) : null}

      <HuginCard />
      <Mme100Card />
      <ReportCard />
    </div>
  );
}

function HuginCard() {
  const enrollment = useHuginEnrollmentQuery();
  const toggle = useSetHuginEnrollmentMutation();
  const enabled = enrollment.data?.enabled ?? false;

  return (
    <AgentCard
      mark="H"
      accent="#ff4d00"
      accent2="#ff6a2b"
      title="HUGIN — Market Memory"
      kicker="Hourly, during market hours"
      description="Every hour the market is open, HUGIN records a short read, grades its previous read against what happened, and builds a durable memory you can review on the HUGIN tab."
      rowLabel="Hourly market memory"
      onStateLabel="On — running hourly"
      enabled={enabled}
      loading={enrollment.isLoading}
      busy={toggle.isPending}
      error={toggle.isError}
      onSave={(next, done) => toggle.mutate(next, { onSuccess: done })}
      onResetError={toggle.reset}
      confirmOn={{
        title: 'Switch on HUGIN?',
        word: 'CONFIRM',
        body: (
          <>
            HUGIN will call your LLM <strong>every hour the market is open</strong>, on every
            trading day, using your own AI tokens, until you switch it off here.
          </>
        )
      }}
    />
  );
}

function Mme100Card() {
  const enrollment = useMme100EnrollmentQuery();
  const toggle = useSetMme100EnrollmentMutation();
  const enabled = enrollment.data?.enabled ?? false;

  return (
    <AgentCard
      mark="M"
      accent="#10b981"
      accent2="#0ea5e9"
      title="MME100 — Pre-Market Analysis"
      kicker="Each trading morning, before the open"
      description="MME100 prepares a full six-section pre-market briefing — global cues, the India setup, sectors, stocks and risks — ready on the MME100 tab before the market opens."
      rowLabel="Daily pre-market briefing"
      onStateLabel="On — runs before the open"
      enabled={enabled}
      loading={enrollment.isLoading}
      busy={toggle.isPending}
      error={toggle.isError}
      onSave={(next, done) => toggle.mutate(next, { onSuccess: done })}
      onResetError={toggle.reset}
    />
  );
}

function ReportCard() {
  const enrollment = useReportEnrollmentQuery();
  const toggle = useSetReportEnrollmentMutation();
  const enabled = enrollment.data?.enabled ?? false;

  return (
    <AgentCard
      mark="R"
      accent="#6366f1"
      accent2="#0ea5e9"
      title="Daily Report - PDF"
      kicker="Each trading morning, delivered to your channel"
      description="A branded multi-page PDF - summary, technicals, options & PCR, a sentiment score and the pre-market outlook - generated each morning and delivered to your connected Telegram."
      rowLabel="Daily PDF report"
      onStateLabel="On - delivered before the open"
      enabled={enabled}
      loading={enrollment.isLoading}
      busy={toggle.isPending}
      error={toggle.isError}
      onSave={(next, done) => toggle.mutate(next, { onSuccess: done })}
      onResetError={toggle.reset}
    />
  );
}

type AgentCardProps = {
  mark: string;
  accent: string;
  accent2: string;
  title: string;
  kicker: string;
  description: ReactNode;
  rowLabel: string;
  onStateLabel: string;
  enabled: boolean;
  loading: boolean;
  busy: boolean;
  error: boolean;
  /** Save the switch. ``done`` runs once the server has accepted it. */
  onSave: (next: boolean, done: () => void) => void;
  onResetError: () => void;
  /** When set, switching on asks for this word to be typed before saving. */
  confirmOn?: { title: string; word: string; body: ReactNode } | undefined;
};

function AgentCard({
  mark,
  accent,
  accent2,
  title,
  kicker,
  description,
  rowLabel,
  onStateLabel,
  enabled,
  loading,
  busy,
  error,
  onSave,
  onResetError,
  confirmOn
}: AgentCardProps) {
  // Each card tones its accent (mark gradient + toggle-on colour) to its agent.
  const style = { '--agent-accent': accent, '--agent-accent-2': accent2 } as CSSProperties;

  // The switch only changes a draft; nothing reaches the server until Save.
  const [draft, setDraft] = useState<boolean | null>(null);
  const [confirming, setConfirming] = useState(false);
  const shown = draft ?? enabled;
  const dirty = draft !== null && draft !== enabled;

  const finish = () => {
    setDraft(null);
    setConfirming(false);
  };
  const cancel = () => {
    setDraft(null);
    setConfirming(false);
    onResetError();
  };
  const save = () => {
    if (draft === null || draft === enabled) return;
    if (draft && confirmOn) {
      onResetError();
      setConfirming(true);
      return;
    }
    onSave(draft, finish);
  };

  return (
    <section className={s.card} style={style}>
      <div className={s.cardHead}>
        <span className={s.mark}>{mark}</span>
        <div>
          <h2 className={s.cardTitle}>{title}</h2>
          <span className={s.cardKicker}>{kicker}</span>
        </div>
      </div>

      <p className={s.cardDesc}>{description}</p>

      <div className={s.row}>
        <div className={s.rowText}>
          <span className={s.rowLabel}>{rowLabel}</span>
          <span className={cx(s.state, enabled ? s.stateOn : s.stateOff)}>
            {loading ? 'Loading…' : enabled ? onStateLabel : 'Off'}
          </span>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={shown}
          aria-label={`Toggle ${title}`}
          className={cx(s.switch, shown && s.switchOn)}
          disabled={loading || busy}
          onClick={() => {
            onResetError();
            setDraft(!shown);
          }}
        >
          <span className={s.knob} />
        </button>
      </div>

      {dirty ? (
        <div className={s.pending} role="status">
          <span className={s.pendingText}>
            Unsaved change: <strong>{draft ? 'switch on' : 'switch off'}</strong>
          </span>
          <div className={s.pendingActions}>
            <Button variant="ghost" onClick={cancel} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy && !confirming}>
              Save
            </Button>
          </div>
        </div>
      ) : null}

      {error && !confirming ? (
        <p className={s.error}>Couldn&apos;t save that just now. Try again.</p>
      ) : null}

      {confirming && confirmOn ? (
        <TypeConfirmDialog
          title={confirmOn.title}
          word={confirmOn.word}
          confirmLabel="Confirm and switch on"
          busy={busy}
          error={error}
          onConfirm={() => onSave(true, finish)}
          onCancel={cancel}
        >
          {confirmOn.body}
        </TypeConfirmDialog>
      ) : null}
    </section>
  );
}
