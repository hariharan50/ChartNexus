/**
 * Hella's answers as blocks: a small, dependency-free markdown reader.
 *
 * It understands what the persona asks Hella to write: headings, paragraphs,
 * bullet and numbered lists, tables, quotes, rules, code fences, and the
 * ```trade block the trade-setup skill emits (rendered as a card), and STRYX's
 * `[STRYX CALL]` template (rendered as a call card). Inline
 * text keeps **bold**, *italic*, `code` and [links](https://…).
 *
 * It never produces HTML: every block is data the page renders with React, so
 * nothing the model writes can inject markup. Links are kept only for http(s).
 */

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'strong'; text: string }
  | { kind: 'em'; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'link'; text: string; href: string };

export interface TradeIdea {
  bias: 'BUY' | 'SELL' | 'HOLD' | 'NO_TRADE';
  conviction: string | null;
  /** "6/10". */
  confidence: string | null;
  instrument: string | null;
  entry: string | null;
  stop: string | null;
  target: string | null;
  target2: string | null;
  riskReward: string | null;
  contract: string | null;
  /** The contract's premium levels, in rupees. */
  premiumEntry: string | null;
  premiumStop: string | null;
  premiumTarget: string | null;
  /** One condition that voids the call. */
  cancelIf: string | null;
  /** Data time and source, e.g. "14:05 IST · live". */
  asOf: string | null;
  timeframe: string | null;
}

/** A STRYX call, read off its `[STRYX CALL]` template (`call_template.py`). */
export interface StryxCallIdea {
  status: 'LIVE' | 'NO_TRADE' | 'WATCHING';
  instrument: string | null;
  entryStyle: string | null;
  trigger: string | null;
  entry: string | null;
  stop: string | null;
  target1: string | null;
  target2: string | null;
  confidence: string | null;
  reasoning: string | null;
  direction: string | null;
  score: string | null;
  premiumEntry: string | null;
  premiumStop: string | null;
  premiumTarget: string | null;
  /** Why the server's confluence gate downgraded a LIVE call, if it did. */
  gate: string | null;
}

export type Block =
  | { kind: 'heading'; level: 1 | 2 | 3; text: Inline[] }
  | { kind: 'paragraph'; lines: Inline[][] }
  | { kind: 'list'; ordered: boolean; items: Inline[][] }
  | { kind: 'table'; head: Inline[][]; rows: Inline[][][] }
  | { kind: 'quote'; lines: Inline[][] }
  | { kind: 'rule' }
  | { kind: 'code'; text: string }
  | { kind: 'trade'; idea: TradeIdea }
  /** A ```trade block still streaming in. */
  | { kind: 'tradePending' }
  | { kind: 'call'; call: StryxCallIdea }
  /** A [STRYX CALL] still streaming in (no Status line yet). */
  | { kind: 'callPending' }
  /** The closing "not investment advice" line. */
  | { kind: 'disclaimer'; text: Inline[] };

/** A link is kept only if it is http(s); anything else (javascript:, data:) is dropped. */
export function safeHref(href: string): string | null {
  try {
    const url = new URL(href);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

const INLINE =
  /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)|(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])/g;

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    const at = match.index ?? 0;
    if (at > last) out.push({ kind: 'text', text: text.slice(last, at) });
    const [whole, bold, code, linkText, href, em] = match;
    if (bold !== undefined) out.push({ kind: 'strong', text: bold });
    else if (code !== undefined) out.push({ kind: 'code', text: code });
    else if (linkText !== undefined && href !== undefined) {
      const safe = safeHref(href);
      out.push(safe ? { kind: 'link', text: linkText, href: safe } : { kind: 'text', text: whole });
    } else if (em !== undefined) out.push({ kind: 'em', text: em });
    last = at + whole.length;
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) });
  return out;
}

const TRADE_KEYS: Record<string, keyof TradeIdea> = {
  bias: 'bias',
  conviction: 'conviction',
  instrument: 'instrument',
  entry: 'entry',
  stop: 'stop',
  'stop loss': 'stop',
  stoploss: 'stop',
  target: 'target',
  target1: 'target',
  'target 1': 'target',
  target2: 'target2',
  'target 2': 'target2',
  risk_reward: 'riskReward',
  'risk reward': 'riskReward',
  'risk-reward': 'riskReward',
  rr: 'riskReward',
  contract: 'contract',
  strike: 'contract',
  confidence: 'confidence',
  premium_entry: 'premiumEntry',
  'premium entry': 'premiumEntry',
  premium_stop: 'premiumStop',
  'premium stop': 'premiumStop',
  premium_target: 'premiumTarget',
  'premium target': 'premiumTarget',
  cancel_if: 'cancelIf',
  'cancel if': 'cancelIf',
  as_of: 'asOf',
  'as of': 'asOf',
  timeframe: 'timeframe'
};

const EMPTY_VALUE = /^(—|-|–|--|n\/a|none|na)$/i;

/** "NO TRADE" / "no-trade" → NO_TRADE; otherwise the first word, upper-cased. */
function biasOf(value: string): string | null {
  const upper = value.toUpperCase();
  if (/^NO[\s_-]*TRADE\b/.test(upper)) return 'NO_TRADE';
  return upper.split(/[\s(]/)[0] ?? null;
}

/** A ```trade block's `key: value` lines, or null when it has no valid bias. */
export function parseTrade(body: string): TradeIdea | null {
  const idea: TradeIdea = {
    bias: 'HOLD',
    conviction: null,
    confidence: null,
    instrument: null,
    entry: null,
    stop: null,
    target: null,
    target2: null,
    riskReward: null,
    contract: null,
    premiumEntry: null,
    premiumStop: null,
    premiumTarget: null,
    cancelIf: null,
    asOf: null,
    timeframe: null
  };
  let bias: string | null = null;
  for (const line of body.split('\n')) {
    const match = /^\s*[-*]?\s*([A-Za-z][\w -]*?)\s*:\s*(.+?)\s*$/.exec(line);
    if (!match) continue;
    const field = TRADE_KEYS[(match[1] ?? '').toLowerCase()];
    const value = (match[2] ?? '').replace(/\*\*/g, '').trim();
    if (!field || EMPTY_VALUE.test(value)) continue;
    if (field === 'bias') bias = biasOf(value);
    else idea[field] = value;
  }
  if (bias !== 'BUY' && bias !== 'SELL' && bias !== 'HOLD' && bias !== 'NO_TRADE') return null;
  return { ...idea, bias };
}

const CALL_HEADER = /^\**\s*\[?\s*STRYX CALL\s*\]?\s*\**:?$/i;

const CALL_KEYS: Record<string, keyof StryxCallIdea> = {
  instrument: 'instrument',
  'entry style': 'entryStyle',
  trigger: 'trigger',
  entry: 'entry',
  sl: 'stop',
  stop: 'stop',
  'stop loss': 'stop',
  'target 1': 'target1',
  target1: 'target1',
  target: 'target1',
  'target 2': 'target2',
  target2: 'target2',
  confidence: 'confidence',
  conviction: 'confidence',
  reasoning: 'reasoning',
  direction: 'direction',
  score: 'score',
  'premium entry': 'premiumEntry',
  'premium sl': 'premiumStop',
  'premium stop': 'premiumStop',
  'premium target': 'premiumTarget',
  gate: 'gate',
  status: 'status'
};

/** `Key: value` on a template line, or null; markdown bold and bullets ignored. */
function callField(line: string): { field: keyof StryxCallIdea; value: string } | null {
  const match = /^\s*[-*]?\s*\**([A-Za-z][A-Za-z0-9 ]*?)\**\s*:\s*\**\s*(.*?)\s*$/.exec(line);
  if (!match) return null;
  const field = CALL_KEYS[(match[1] ?? '').trim().toLowerCase()];
  if (!field) return null;
  return { field, value: (match[2] ?? '').replace(/\*\*/g, '').trim() };
}

function callStatus(raw: string): StryxCallIdea['status'] {
  const value = raw.toUpperCase();
  if (value.includes('NO') && value.includes('TRADE')) return 'NO_TRADE';
  if (value.startsWith('WATCH')) return 'WATCHING';
  if (value.startsWith('LIVE')) return 'LIVE';
  return 'NO_TRADE';
}

/**
 * The template's lines into a call. Mirrors the server's journal parser: an
 * unreadable status is NO TRADE, and LIVE without both an entry and a stop is
 * downgraded to NO TRADE ("no stop, no call").
 */
export function parseCall(lines: string[]): { call: StryxCallIdea; hasStatus: boolean } {
  const call: StryxCallIdea = {
    status: 'NO_TRADE',
    instrument: null,
    entryStyle: null,
    trigger: null,
    entry: null,
    stop: null,
    target1: null,
    target2: null,
    confidence: null,
    reasoning: null,
    direction: null,
    score: null,
    premiumEntry: null,
    premiumStop: null,
    premiumTarget: null,
    gate: null
  };
  let hasStatus = false;
  let last: keyof StryxCallIdea | null = null;
  for (const line of lines) {
    const found = callField(line);
    if (found) {
      last = found.field;
      if (found.field === 'status') {
        call.status = callStatus(found.value);
        hasStatus = true;
      } else if (!EMPTY_VALUE.test(found.value) && found.value !== '') {
        call[found.field] = found.value;
      }
    } else if ((last === 'reasoning' || last === 'trigger') && line.trim()) {
      // A wrapped Reasoning / Trigger line continues the field.
      call[last] = `${call[last] ?? ''} ${line.trim()}`.trim();
    }
  }
  if (call.status === 'LIVE' && !(call.entry && call.stop)) call.status = 'NO_TRADE';
  return { call, hasStatus };
}

const GATE_LINE = /^\s*\**\s*Gate\s*\**\s*:\s*(.+?)\s*$/i;
const WATCHING_LINE = /^\s*\**\s*Status\s*\**\s*:\s*\**\s*WATCHING/i;

/** A gate note ("Gate: …" then "Status: WATCHING") right after a call, or null. */
export function takeGate(lines: string[], start: number): { reason: string; next: number } | null {
  let i = start;
  while (i < lines.length && (lines[i] ?? '').trim() === '') i += 1;
  const gate = GATE_LINE.exec(lines[i] ?? '');
  if (!gate) return null;
  const reason = (gate[1] ?? '').replace(/\*\*/g, '').split(/\.\s+Downgraded/i)[0] ?? '';
  for (let j = i + 1; j < Math.min(lines.length, i + 4); j += 1) {
    if (WATCHING_LINE.test(lines[j] ?? '')) return { reason: reason.trim(), next: j + 1 };
  }
  return null;
}

/**
 * The template's lines after a `[STRYX CALL]` header. It runs until Status,
 * taking wrapped Reasoning / Trigger lines and blank lines between fields;
 * anything else (the disclaimer, a remark) ends it.
 */
function takeCall(lines: string[], start: number): { body: string[]; next: number } {
  const body: string[] = [];
  let i = start;
  let last: keyof StryxCallIdea | null = null;
  while (i < lines.length) {
    const line = lines[i] ?? '';
    const found = callField(line);
    if (found) {
      body.push(line);
      i += 1;
      if (found.field === 'status') break;
      last = found.field;
      continue;
    }
    if (line.trim() === '') {
      let j = i + 1;
      while (j < lines.length && (lines[j] ?? '').trim() === '') j += 1;
      if (j < lines.length && callField(lines[j] ?? '')) {
        i = j;
        continue;
      }
      break;
    }
    if (last !== 'reasoning' && last !== 'trigger') break;
    body.push(line);
    i += 1;
  }
  return { body, next: i };
}

const DISCLAIMER = /not investment advice|not financial advice|educational market analysis/i;

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());
}

const IS_TABLE_RULE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;

/**
 * Split an answer into blocks. ``streaming`` marks an unclosed ```trade fence
 * as pending rather than showing its half-written lines.
 */
export function parseAnswer(text: string, streaming = false): Block[] {
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? '';
    const trimmed = line.trim();

    if (trimmed === '') {
      i += 1;
      continue;
    }

    const fence = /^```\s*([\w-]*)\s*$/.exec(trimmed);
    if (fence) {
      const lang = (fence[1] ?? '').toLowerCase();
      const body: string[] = [];
      i += 1;
      let closed = false;
      while (i < lines.length) {
        if ((lines[i] ?? '').trim().startsWith('```')) {
          closed = true;
          i += 1;
          break;
        }
        body.push(lines[i] ?? '');
        i += 1;
      }
      if (lang === 'trade') {
        if (!closed && streaming) {
          blocks.push({ kind: 'tradePending' });
          continue;
        }
        const idea = parseTrade(body.join('\n'));
        blocks.push(idea ? { kind: 'trade', idea } : { kind: 'code', text: body.join('\n') });
      } else if (CALL_HEADER.test((body.find((l) => l.trim()) ?? '').trim())) {
        const { call, hasStatus } = parseCall(body);
        blocks.push(
          streaming && !closed && !hasStatus ? { kind: 'callPending' } : { kind: 'call', call }
        );
      } else {
        blocks.push({ kind: 'code', text: body.join('\n') });
      }
      continue;
    }

    if (CALL_HEADER.test(trimmed)) {
      const { body, next } = takeCall(lines, i + 1);
      i = next;
      const { call, hasStatus } = parseCall(body);
      // The server's confluence gate appends "Gate: <why>" and a later
      // "Status: WATCHING"; the last Status wins, as in the journal.
      const gated = takeGate(lines, i);
      if (gated) {
        call.gate = gated.reason;
        call.status = 'WATCHING';
        i = gated.next;
      }
      // Still streaming and no Status yet: the template is half-written.
      const pending = streaming && !hasStatus && i >= lines.length;
      blocks.push(pending ? { kind: 'callPending' } : { kind: 'call', call });
      continue;
    }

    const heading = HEADING.exec(trimmed);
    if (heading) {
      const level = Math.min(3, (heading[1] ?? '#').length) as 1 | 2 | 3;
      blocks.push({ kind: 'heading', level, text: parseInline(heading[2] ?? '') });
      i += 1;
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push({ kind: 'rule' });
      i += 1;
      continue;
    }

    if (trimmed.startsWith('|') && IS_TABLE_RULE.test(lines[i + 1] ?? '')) {
      const head = splitRow(trimmed).map(parseInline);
      const rows: Inline[][][] = [];
      i += 2;
      while (i < lines.length && (lines[i] ?? '').trim().startsWith('|')) {
        rows.push(splitRow(lines[i] ?? '').map(parseInline));
        i += 1;
      }
      blocks.push({ kind: 'table', head, rows });
      continue;
    }

    if (trimmed.startsWith('>')) {
      const quote: Inline[][] = [];
      while (i < lines.length && (lines[i] ?? '').trim().startsWith('>')) {
        quote.push(parseInline((lines[i] ?? '').trim().replace(/^>\s?/, '')));
        i += 1;
      }
      blocks.push({ kind: 'quote', lines: quote });
      continue;
    }

    const bullet = BULLET.exec(line);
    const numbered = NUMBERED.exec(line);
    if (bullet || numbered) {
      const ordered = !bullet;
      const pattern = ordered ? NUMBERED : BULLET;
      const items: Inline[][] = [];
      while (i < lines.length) {
        const item = pattern.exec(lines[i] ?? '');
        if (!item) break;
        items.push(parseInline(item[1] ?? ''));
        i += 1;
      }
      blocks.push({ kind: 'list', ordered, items });
      continue;
    }

    const para: string[] = [];
    while (i < lines.length) {
      const next = lines[i] ?? '';
      const t = next.trim();
      if (
        t === '' ||
        t.startsWith('```') ||
        CALL_HEADER.test(t) ||
        HEADING.test(t) ||
        t.startsWith('>') ||
        (t.startsWith('|') && IS_TABLE_RULE.test(lines[i + 1] ?? '')) ||
        BULLET.test(next) ||
        NUMBERED.test(next)
      ) {
        break;
      }
      para.push(t);
      i += 1;
    }
    const joined = para.join(' ');
    if (para.length === 1 && DISCLAIMER.test(joined) && joined.length < 220) {
      blocks.push({ kind: 'disclaimer', text: parseInline(joined) });
    } else {
      blocks.push({ kind: 'paragraph', lines: para.map(parseInline) });
    }
  }
  return blocks;
}
