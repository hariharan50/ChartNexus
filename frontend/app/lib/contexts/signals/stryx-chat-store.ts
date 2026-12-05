/**
 * STRYX's saved chats: the same store as Hella's (many per user, kept 7 IST
 * days, a past day read-only) under its own keys, so the two agents' chats
 * never mix. The earlier one-chat-per-instrument format (`mc.stryx.chat.`) is
 * imported once and removed.
 */

import { createChatStore } from './chat-store';

export const stryxChats = createChatStore('mc.stryx.chats.', 'mc.stryx.chat.');

export const { listChats, saveChat, deleteChat, clearAllChats } = stryxChats;
