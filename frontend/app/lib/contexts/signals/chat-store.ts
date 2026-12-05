/**
 * Hella's saved chats: many per user, kept for 7 IST days, in `localStorage`.
 *
 * The server keeps the model's memory of a conversation (its session) until
 * the end of the IST day. The browser keeps the transcript longer so the
 * sidebar can list the week's chats, but a chat from an earlier day opens
 * read-only: its server session has expired.
 *
 * Isolation rules the storage key encodes, so one browser shared by two
 * people never crosses streams:
 *  - **Per user**: one key per signed-in user id.
 *  - **Bounded**: chats older than {@link KEEP_DAYS} days are dropped on load,
 *    and at most {@link MAX_CHATS} are kept, oldest removed first.
 *
 * `clearAllChats()` wipes every stored Hella chat (new and old format) on
 * sign-out. STRYX keeps its chats the same way under its own keys: see
 * `stryx-chat-store.ts`, built with {@link createChatStore}.
 */

import type { ChatMessage, HellaChat } from './types';

export const KEEP_DAYS = 7;
export const MAX_CHATS = 50;
const TITLE_CHARS = 60;
const DAY_MS = 86_400_000;

/** Today's date in IST as `YYYY-MM-DD`: the read-only boundary. */
export function istDay(at: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(at);
}

/** Whole IST days between two `YYYY-MM-DD` dates (`later - earlier`). */
export function daysBetween(earlier: string, later: string): number {
  return Math.round((Date.parse(later) - Date.parse(earlier)) / DAY_MS);
}

/** An id unique across reloads (a module counter restarts at every page load). */
export function uid(prefix = 'c'): string {
  const random = Math.random().toString(36).slice(2, 8);
  return `${prefix}${Date.now().toString(36)}${random}`;
}

/** A chat title from its first question. */
export function titleFrom(question: string): string {
  const flat = question.replace(/\s+/g, ' ').trim();
  return flat.length > TITLE_CHARS ? `${flat.slice(0, TITLE_CHARS - 1).trimEnd()}…` : flat;
}

/** A past day's chat cannot continue: the server forgot it at the IST day end. */
export function isReadOnly(chat: HellaChat, today: string = istDay()): boolean {
  return chat.day !== today;
}

export function newChat(symbol: string, now: Date = new Date()): HellaChat {
  return {
    id: uid(),
    title: 'New chat',
    symbol,
    day: istDay(now),
    sessionId: null,
    createdAt: now.getTime(),
    updatedAt: now.getTime(),
    messages: []
  };
}

/** Drop in-flight flags: a chat reloaded mid-stream must render as settled. */
function settle(messages: ChatMessage[]): ChatMessage[] {
  return messages.map((msg) => (msg.streaming ? { ...msg, streaming: false } : msg));
}

function storage(): Storage | null {
  return typeof window === 'undefined' ? null : window.localStorage;
}

function isChat(value: unknown): value is HellaChat {
  if (!value || typeof value !== 'object') return false;
  const chat = value as Partial<HellaChat>;
  return (
    typeof chat.id === 'string' &&
    typeof chat.symbol === 'string' &&
    typeof chat.day === 'string' &&
    Array.isArray(chat.messages)
  );
}

/** Newest first, within {@link KEEP_DAYS} days, at most {@link MAX_CHATS}. */
function prune(chats: HellaChat[], today: string): HellaChat[] {
  return chats
    .filter((chat) => daysBetween(chat.day, today) < KEEP_DAYS)
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .slice(0, MAX_CHATS);
}

export interface ChatStore {
  listChats: (userId: string, today?: string) => HellaChat[];
  saveChat: (userId: string, chat: HellaChat, today?: string) => HellaChat[];
  deleteChat: (userId: string, id: string) => HellaChat[];
  clearAllChats: () => void;
}

/**
 * One agent's chat store. ``prefix`` is the per-user key prefix; ``legacyPrefix``
 * is the earlier one-chat-per-instrument format (`<legacy><user>.<SYMBOL>`),
 * imported once and then removed.
 */
export function createChatStore(prefix: string, legacyPrefix: string): ChatStore {
  const keyFor = (userId: string) => `${prefix}${userId}`;

  function read(userId: string): HellaChat[] {
    const store = storage();
    if (!store) return [];
    try {
      const raw = store.getItem(keyFor(userId));
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.filter(isChat) : [];
    } catch {
      return [];
    }
  }

  function write(userId: string, chats: HellaChat[]): void {
    const store = storage();
    if (!store) return;
    try {
      store.setItem(keyFor(userId), JSON.stringify(chats));
    } catch {
      // Storage full or disabled: keep the newest half and try once more.
      try {
        store.setItem(keyFor(userId), JSON.stringify(chats.slice(0, Math.ceil(chats.length / 2))));
      } catch {
        // Nothing more to do: the chats simply won't survive a reload.
      }
    }
  }

  /** Convert the old one-chat-per-instrument keys of this user, then remove them. */
  function importLegacy(userId: string, chats: HellaChat[]): HellaChat[] {
    const store = storage();
    if (!store) return chats;
    const own = `${legacyPrefix}${userId}.`;
    const keys: string[] = [];
    for (let i = 0; i < store.length; i += 1) {
      const key = store.key(i);
      if (key && key.startsWith(own)) keys.push(key);
    }
    if (keys.length === 0) return chats;
    const imported: HellaChat[] = [];
    for (const key of keys) {
      try {
        const old = JSON.parse(store.getItem(key) ?? 'null') as {
          day?: string;
          sessionId?: string | null;
          messages?: ChatMessage[];
        } | null;
        const messages = Array.isArray(old?.messages) ? settle(old.messages) : [];
        const first = messages.find((msg) => msg.role === 'user');
        if (old?.day && first) {
          const at = Date.parse(`${old.day}T09:00:00+05:30`);
          imported.push({
            id: uid(),
            title: titleFrom(first.text),
            symbol: key.slice(own.length),
            day: old.day,
            sessionId: old.sessionId ?? null,
            createdAt: at,
            updatedAt: at,
            messages
          });
        }
      } catch {
        // A corrupt old entry is dropped.
      }
      store.removeItem(key);
    }
    return [...chats, ...imported];
  }

  return {
    /** Every chat of this user, newest first (old ones pruned, old format imported). */
    listChats(userId, today = istDay()) {
      if (!userId) return [];
      const stored = read(userId);
      const chats = prune(importLegacy(userId, stored), today).map((chat) => ({
        ...chat,
        messages: settle(chat.messages)
      }));
      if (chats.length !== stored.length || chats.some((chat, i) => chat.id !== stored[i]?.id)) {
        write(userId, chats);
      }
      return chats;
    },

    /** Insert or replace one chat (moved to the top), then prune. */
    saveChat(userId, chat, today = istDay()) {
      if (!userId) return [];
      const others = read(userId).filter((existing) => existing.id !== chat.id);
      const chats = prune([{ ...chat, messages: settle(chat.messages) }, ...others], today);
      write(userId, chats);
      return chats;
    },

    deleteChat(userId, id) {
      if (!userId) return [];
      const chats = read(userId).filter((chat) => chat.id !== id);
      write(userId, chats);
      return chats;
    },

    /** Remove every stored chat of this agent, both formats: called on sign-out. */
    clearAllChats() {
      const store = storage();
      if (!store) return;
      try {
        const keys: string[] = [];
        for (let i = 0; i < store.length; i += 1) {
          const key = store.key(i);
          if (key && (key.startsWith(prefix) || key.startsWith(legacyPrefix))) keys.push(key);
        }
        keys.forEach((key) => store.removeItem(key));
      } catch {
        // Ignore: nothing we can do if storage is unavailable.
      }
    }
  };
}

/** Hella's chats: `mc.hella.chats.<user>` (earlier format `mc.hella.chat.`). */
export const hellaChats = createChatStore('mc.hella.chats.', 'mc.hella.chat.');

export const { listChats, saveChat, deleteChat, clearAllChats } = hellaChats;
