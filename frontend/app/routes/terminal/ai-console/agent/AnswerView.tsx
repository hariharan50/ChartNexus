import type { ReactNode } from 'react';
import {
  parseAnswer,
  parseInline,
  type Block,
  type Inline,
  type StryxCallIdea,
  type TradeIdea
} from '$contexts/signals/answer-format';
import { cx } from '$shared/ui/cx';
import s from './AnswerView.module.css';

/** One agent answer (Hella or STRYX), rendered from markdown blocks (never raw HTML). */
export default function AnswerView({ text, streaming }: { text: string; streaming: boolean }) {
  const blocks = parseAnswer(text, streaming);
  return (
    <div className={s.answer}>
      {blocks.map((block, index) => (
        <BlockView key={index} block={block} />
      ))}
      {streaming ? <span className={s.caret} aria-hidden="true" /> : null}
    </div>
  );
}

function InlineView({ parts }: { parts: Inline[] }) {
  return (
    <>
      {parts.map((part, index) => {
        switch (part.kind) {
          case 'strong':
            return <strong key={index}>{part.text}</strong>;
          case 'em':
            return <em key={index}>{part.text}</em>;
          case 'code':
            return (
              <code key={index} className={s.inlineCode}>
                {part.text}
              </code>
            );
          case 'link':
            return (
              <a
                key={index}
                className={s.link}
                href={part.href}
                target="_blank"
                rel="noopener noreferrer nofollow"
              >
                {part.text}
              </a>
            );
          default:
            return <span key={index}>{part.text}</span>;
        }
      })}
    </>
  );
}

function BlockView({ block }: { block: Block }): ReactNode {
  switch (block.kind) {
    case 'heading': {
      const Tag = block.level === 1 ? 'h2' : block.level === 2 ? 'h3' : 'h4';
      return (
        <Tag className={cx(s.heading, s[`h${block.level}`])}>
          <InlineView parts={block.text} />
        </Tag>
      );
    }
    case 'paragraph':
      return (
        <p className={s.paragraph}>
          {block.lines.map((line, index) => (
            <span key={index}>
              {index ? <br /> : null}
              <InlineView parts={line} />
            </span>
          ))}
        </p>
      );
    case 'list': {
      const items = block.items.map((item, index) => (
        <li key={index} className={s.item}>
          <InlineView parts={item} />
        </li>
      ));
      return block.ordered ? (
        <ol className={cx(s.list, s.ordered)}>{items}</ol>
      ) : (
        <ul className={s.list}>{items}</ul>
      );
    }
    case 'table':
      return (
        <div className={s.tableWrap}>
          <table className={s.table}>
            <thead>
              <tr>
                {block.head.map((cell, index) => (
                  <th key={index} className={s.th} scope="col">
                    <InlineView parts={cell} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, c) => (
                    <td key={c} className={s.td}>
                      <InlineView parts={cell} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case 'quote':
      return (
        <blockquote className={s.quote}>
          {block.lines.map((line, index) => (
            <p key={index} className={s.quoteLine}>
              <InlineView parts={line} />
            </p>
          ))}
        </blockquote>
      );
    case 'rule':
      return <hr className={s.rule} />;
    case 'code':
      return (
        <pre className={s.code}>
          <code>{block.text}</code>
        </pre>
      );
    case 'trade':
      return <TradeCard idea={block.idea} />;
    case 'tradePending':
      return (
        <div className={cx(s.trade, s.pending)} role="status">
          Building the trade card…
        </div>
      );
    case 'call':
      return <CallCard call={block.call} />;
    case 'callPending':
      return (
        <div className={cx(s.trade, s.pending)} role="status">
          Building the call…
        </div>
      );
    case 'disclaimer':
      return (
        <p className={s.disclaimer}>
          <InlineView parts={block.text} />
        </p>
      );
  }
}

const BIAS_CLASS: Record<TradeIdea['bias'], string | undefined> = {
  BUY: s.buy,
  SELL: s.sell,
  HOLD: s.hold,
  NO_TRADE: s.hold
};

const BIAS_WORD: Record<TradeIdea['bias'], string> = {
  BUY: 'Buy',
  SELL: 'Sell',
  HOLD: 'Hold',
  NO_TRADE: 'No trade'
};

/** The ```trade block as a card: bias, then entry / stop / targets, then R:R. */
export function TradeCard({ idea }: { idea: TradeIdea }) {
  const meta = [idea.instrument, idea.timeframe].filter(Boolean).join(' · ');
  const tiles: { label: string; value: string; tone?: string | undefined }[] = [];
  if (idea.entry) tiles.push({ label: 'Entry', value: idea.entry });
  if (idea.stop) tiles.push({ label: 'Stop loss', value: idea.stop, tone: s.toneStop });
  if (idea.target) tiles.push({ label: 'Target', value: idea.target, tone: s.toneTarget });
  if (idea.target2) tiles.push({ label: 'Target 2', value: idea.target2, tone: s.toneTarget });
  const premiums: { label: string; value: string; tone?: string | undefined }[] = [];
  if (idea.premiumEntry) premiums.push({ label: 'Premium entry', value: idea.premiumEntry });
  if (idea.premiumStop)
    premiums.push({ label: 'Premium stop', value: idea.premiumStop, tone: s.toneStop });
  if (idea.premiumTarget)
    premiums.push({ label: 'Premium target', value: idea.premiumTarget, tone: s.toneTarget });

  return (
    <section className={cx(s.trade, BIAS_CLASS[idea.bias])} aria-label="Trade idea">
      <header className={s.tradeHead}>
        <span className={s.tradeLabel}>Trade idea</span>
        <span className={s.biasPill}>{BIAS_WORD[idea.bias]}</span>
        {idea.conviction ? (
          <span className={s.conviction}>{idea.conviction} conviction</span>
        ) : null}
        {idea.confidence ? (
          <span className={s.conviction}>Confidence {idea.confidence}</span>
        ) : null}
        {meta ? <span className={s.tradeMeta}>{meta}</span> : null}
      </header>

      {tiles.length ? (
        <dl className={s.tiles}>
          {tiles.map((tile) => (
            <div key={tile.label} className={s.tile}>
              <dt className={s.tileLabel}>{tile.label}</dt>
              <dd className={cx(s.tileValue, tile.tone)}>
                <TileValue value={tile.value} />
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className={s.noSetup}>No trade for now: wait for a cleaner setup.</p>
      )}

      {premiums.length ? (
        <dl className={s.tiles} aria-label="Option premium levels">
          {premiums.map((tile) => (
            <div key={tile.label} className={s.tile}>
              <dt className={s.tileLabel}>{tile.label}</dt>
              <dd className={cx(s.tileValue, tile.tone)}>
                <TileValue value={tile.value} />
              </dd>
            </div>
          ))}
        </dl>
      ) : null}

      {idea.riskReward || idea.contract || idea.cancelIf || idea.asOf ? (
        <footer className={s.tradeFoot}>
          {idea.riskReward ? (
            <span>
              Risk : reward <strong>{idea.riskReward}</strong>
            </span>
          ) : null}
          {idea.contract ? (
            <span>
              Contract <strong>{idea.contract}</strong>
            </span>
          ) : null}
          {idea.cancelIf ? (
            <span>
              Cancel if <strong>{idea.cancelIf}</strong>
            </span>
          ) : null}
          {idea.asOf ? <span>Data {idea.asOf}</span> : null}
        </footer>
      ) : null}
    </section>
  );
}

/** "79,530 – 79,560 (on a break above 79,560)": the number, then the note small. */
function TileValue({ value }: { value: string }) {
  const match = /^(.*?\d.*?)\s*\((.+)\)\s*$/.exec(value);
  if (!match) return <>{value}</>;
  return (
    <>
      {match[1]}
      <span className={s.tileNote}>{match[2]}</span>
    </>
  );
}

const CALL_WORD: Record<StryxCallIdea['status'], string> = {
  LIVE: 'Live',
  WATCHING: 'Watching',
  NO_TRADE: 'No trade'
};

/** A LIVE call's colour follows the option side: CE is bullish, PE bearish. */
function callClass(call: StryxCallIdea): string | undefined {
  if (call.status === 'WATCHING') return s.watch;
  if (call.status === 'NO_TRADE') return s.hold;
  const side = (call.instrument ?? '').toUpperCase();
  if (/\bPE\b|\bPUT\b/.test(side)) return s.sell;
  if (/\bCE\b|\bCALL\b/.test(side)) return s.buy;
  return s.live;
}

/** STRYX's [STRYX CALL] template as a card: status, instrument, levels, the why. */
export function CallCard({ call }: { call: StryxCallIdea }) {
  const tiles: { label: string; value: string; tone?: string | undefined }[] = [];
  if (call.entry) tiles.push({ label: 'Entry', value: call.entry });
  if (call.stop) tiles.push({ label: 'Stop loss', value: call.stop, tone: s.toneStop });
  if (call.target1) tiles.push({ label: 'Target 1', value: call.target1, tone: s.toneTarget });
  if (call.target2) tiles.push({ label: 'Target 2', value: call.target2, tone: s.toneTarget });
  if (call.premiumEntry) tiles.push({ label: 'Premium entry', value: call.premiumEntry });
  if (call.premiumStop)
    tiles.push({ label: 'Premium SL', value: call.premiumStop, tone: s.toneStop });
  if (call.premiumTarget)
    tiles.push({ label: 'Premium target', value: call.premiumTarget, tone: s.toneTarget });
  const meta = [call.entryStyle && `${call.entryStyle} entry`, call.direction]
    .filter(Boolean)
    .join(' · ');

  return (
    <section className={cx(s.trade, callClass(call))} aria-label="STRYX call">
      <header className={s.tradeHead}>
        <span className={s.tradeLabel}>STRYX call</span>
        <span className={s.biasPill}>{CALL_WORD[call.status]}</span>
        {call.score ? <span className={s.conviction}>Score {call.score}</span> : null}
        {call.confidence ? (
          <span className={s.conviction}>{call.confidence} confidence</span>
        ) : null}
        {meta ? <span className={s.tradeMeta}>{meta}</span> : null}
      </header>

      {call.instrument ? <p className={s.callInstrument}>{call.instrument}</p> : null}

      {call.gate ? (
        <p className={s.noSetup} role="note">
          Gate: {call.gate}. Downgraded to watching; it does not use a LIVE call.
        </p>
      ) : null}

      {tiles.length ? (
        <dl className={s.tiles}>
          {tiles.map((tile) => (
            <div key={tile.label} className={s.tile}>
              <dt className={s.tileLabel}>{tile.label}</dt>
              <dd className={cx(s.tileValue, tile.tone)}>
                <TileValue value={tile.value} />
              </dd>
            </div>
          ))}
        </dl>
      ) : call.status === 'NO_TRADE' ? (
        <p className={s.noSetup}>No edge right now: stay flat.</p>
      ) : null}

      {call.trigger || call.reasoning ? (
        <dl className={s.callNotes}>
          {call.trigger ? (
            <div className={s.callNote}>
              <dt className={s.callNoteLabel}>Trigger</dt>
              <dd className={s.callNoteText}>
                <InlineView parts={parseInline(call.trigger)} />
              </dd>
            </div>
          ) : null}
          {call.reasoning ? (
            <div className={s.callNote}>
              <dt className={s.callNoteLabel}>Why</dt>
              <dd className={s.callNoteText}>
                <InlineView parts={parseInline(call.reasoning)} />
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </section>
  );
}
