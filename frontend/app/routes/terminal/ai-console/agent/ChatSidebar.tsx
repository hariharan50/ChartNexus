import { useMemo, useState } from 'react';
import type { HellaChat } from '$contexts/signals/types';
import { daysBetween, istDay } from '$contexts/signals/chat-store';
import { cx } from '$shared/ui/cx';
import { HELLA_AGENT, type ChatAgent } from './chat-agent';
import s from './ChatSidebar.module.css';

interface Props {
  chats: HellaChat[];
  activeId: string | null;
  busy: boolean;
  open: boolean;
  onNew: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  onInfo: () => void;
  onClose: () => void;
  agent?: ChatAgent;
}

type Group = { label: string; chats: HellaChat[] };

/** Today / Yesterday / Earlier this week, newest first within each. */
export function groupChats(chats: HellaChat[], today: string = istDay()): Group[] {
  const groups: Group[] = [
    { label: 'Today', chats: [] },
    { label: 'Yesterday', chats: [] },
    { label: 'Earlier this week', chats: [] }
  ];
  for (const chat of chats) {
    const age = daysBetween(chat.day, today);
    const group = age <= 0 ? groups[0] : age === 1 ? groups[1] : groups[2];
    group?.chats.push(chat);
  }
  return groups.filter((group) => group.chats.length > 0);
}

function matches(chat: HellaChat, query: string): boolean {
  if (!query) return true;
  const q = query.toLowerCase();
  return (
    chat.title.toLowerCase().includes(q) ||
    chat.symbol.toLowerCase().includes(q) ||
    chat.messages.some((msg) => msg.text.toLowerCase().includes(q))
  );
}

export default function ChatSidebar({
  chats,
  activeId,
  busy,
  open,
  onNew,
  onOpen,
  onDelete,
  onInfo,
  onClose,
  agent = HELLA_AGENT
}: Props) {
  const [query, setQuery] = useState('');
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const shown = useMemo(
    () =>
      groupChats(chats.filter((chat) => chat.messages.length > 0 && matches(chat, query.trim()))),
    [chats, query]
  );

  return (
    <aside className={cx(s.sidebar, open && s.open)} aria-label={`${agent.name} chats`}>
      <div className={s.top}>
        <button type="button" className={s.newChat} onClick={onNew} disabled={busy}>
          <span className={s.plus} aria-hidden="true">
            +
          </span>
          New chat
        </button>
        <button type="button" className={s.closeDrawer} onClick={onClose} aria-label="Close chats">
          ×
        </button>
      </div>

      <label className={s.search}>
        <span className={s.searchIcon} aria-hidden="true">
          ⌕
        </span>
        <input
          className={s.searchInput}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search chats"
          aria-label="Search chats"
        />
      </label>

      <nav className={s.list} aria-label="Recent chats">
        {shown.length === 0 ? (
          <p className={s.none}>{query ? 'No chat matches that.' : 'Your chats will show here.'}</p>
        ) : (
          shown.map((group) => (
            <div key={group.label} className={s.group}>
              <div className={s.groupLabel}>{group.label}</div>
              {group.chats.map((chat) => (
                <div key={chat.id} className={cx(s.row, chat.id === activeId && s.active)}>
                  {confirmId === chat.id ? (
                    <div className={s.confirm}>
                      <span className={s.confirmText}>Delete this chat?</span>
                      <button
                        type="button"
                        className={cx(s.confirmBtn, s.danger)}
                        onClick={() => {
                          setConfirmId(null);
                          onDelete(chat.id);
                        }}
                      >
                        Delete
                      </button>
                      <button
                        type="button"
                        className={s.confirmBtn}
                        onClick={() => setConfirmId(null)}
                      >
                        Keep
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        className={s.rowMain}
                        onClick={() => onOpen(chat.id)}
                        disabled={busy && chat.id !== activeId}
                        aria-current={chat.id === activeId ? 'page' : undefined}
                        title={chat.title}
                      >
                        <span className={s.rowTitle}>{chat.title}</span>
                        <span className={s.tag}>{chat.symbol}</span>
                      </button>
                      <button
                        type="button"
                        className={s.rowDelete}
                        onClick={() => setConfirmId(chat.id)}
                        disabled={busy && chat.id === activeId}
                        aria-label={`Delete chat: ${chat.title}`}
                      >
                        ×
                      </button>
                    </>
                  )}
                </div>
              ))}
            </div>
          ))
        )}
      </nav>

      <div className={s.foot}>
        <span className={s.mark} aria-hidden="true">
          {agent.mark}
        </span>
        <div className={s.footText}>
          <div className={s.footName}>{agent.name}</div>
          <div className={s.footSub}>{agent.tagline}</div>
        </div>
        <button
          type="button"
          className={s.info}
          onClick={onInfo}
          aria-label={`About ${agent.name}`}
        >
          i
        </button>
      </div>
    </aside>
  );
}
