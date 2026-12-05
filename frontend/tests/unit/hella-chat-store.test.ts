import { beforeEach, describe, expect, it } from 'vitest';
import {
  MAX_CHATS,
  clearAllChats,
  deleteChat,
  isReadOnly,
  listChats,
  newChat,
  saveChat,
  titleFrom
} from '../../app/lib/contexts/signals/chat-store';
import type { HellaChat } from '../../app/lib/contexts/signals/types';

/** Hella's saved chats: per user, kept 7 IST days, capped, old format imported. */

const TODAY = '2026-12-05';

function chat(id: string, day: string, updatedAt = 1): HellaChat {
  return {
    ...newChat('NIFTY'),
    id,
    title: id,
    day,
    updatedAt,
    messages: [{ id: `${id}-u`, role: 'user', text: `question ${id}` }]
  };
}

describe('chat-store', () => {
  beforeEach(() => window.localStorage.clear());

  it('saves, lists newest first and deletes', () => {
    saveChat('u1', chat('a', TODAY, 1), TODAY);
    saveChat('u1', chat('b', TODAY, 2), TODAY);
    expect(listChats('u1', TODAY).map((c) => c.id)).toEqual(['b', 'a']);
    deleteChat('u1', 'b');
    expect(listChats('u1', TODAY).map((c) => c.id)).toEqual(['a']);
  });

  it('keeps users apart', () => {
    saveChat('u1', chat('a', TODAY), TODAY);
    expect(listChats('u2', TODAY)).toEqual([]);
  });

  it('drops chats older than 7 days', () => {
    saveChat('u1', chat('week', '2026-11-29'), TODAY);
    saveChat('u1', chat('old', '2026-11-28'), TODAY);
    expect(listChats('u1', TODAY).map((c) => c.id)).toEqual(['week']);
  });

  it(`keeps at most ${MAX_CHATS} chats`, () => {
    for (let i = 0; i < MAX_CHATS + 5; i += 1) saveChat('u1', chat(`c${i}`, TODAY, i), TODAY);
    const ids = listChats('u1', TODAY).map((c) => c.id);
    expect(ids).toHaveLength(MAX_CHATS);
    expect(ids[0]).toBe(`c${MAX_CHATS + 4}`);
    expect(ids).not.toContain('c0');
  });

  it('settles a chat saved mid-stream', () => {
    const c = chat('a', TODAY);
    c.messages.push({ id: 'x', role: 'agent', text: 'half', streaming: true });
    saveChat('u1', c, TODAY);
    expect(listChats('u1', TODAY)[0]?.messages.some((m) => m.streaming)).toBe(false);
  });

  it('imports the old one-chat-per-instrument format once', () => {
    window.localStorage.setItem(
      'mc.hella.chat.u1.SENSEX',
      JSON.stringify({
        day: TODAY,
        sessionId: 's1',
        messages: [{ id: 'm1', role: 'user', text: 'Where is my stop?' }]
      })
    );
    const chats = listChats('u1', TODAY);
    expect(chats).toHaveLength(1);
    expect(chats[0]).toMatchObject({
      symbol: 'SENSEX',
      sessionId: 's1',
      title: 'Where is my stop?'
    });
    expect(window.localStorage.getItem('mc.hella.chat.u1.SENSEX')).toBeNull();
    expect(listChats('u1', TODAY)).toHaveLength(1);
  });

  it('clears both formats on sign-out', () => {
    saveChat('u1', chat('a', TODAY), TODAY);
    window.localStorage.setItem('mc.hella.chat.u2.NIFTY', '{}');
    window.localStorage.setItem('other', 'keep');
    clearAllChats();
    expect(window.localStorage.length).toBe(1);
    expect(window.localStorage.getItem('other')).toBe('keep');
  });

  it('marks a past day read-only', () => {
    expect(isReadOnly(chat('a', '2026-12-04'), TODAY)).toBe(true);
    expect(isReadOnly(chat('a', TODAY), TODAY)).toBe(false);
  });

  it('titles a chat from its first question', () => {
    expect(titleFrom('  Give me   a trade idea ')).toBe('Give me a trade idea');
    expect(titleFrom('x'.repeat(100))).toHaveLength(60);
  });
});
