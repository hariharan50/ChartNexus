/** Who is answering in the shared chat layout (Hella, STRYX). */
export interface ChatAgent {
  /** Display name, e.g. "Hella". */
  name: string;
  /** The single-letter mark beside each answer. */
  mark: string;
  /** Sidebar footer line under the name. */
  tagline: string;
  /** Shown while the agent calls its tools. */
  reading: string;
  /** Shown before the first tool or token. */
  thinking: string;
  /** Composer placeholder verb: "Ask Hella about NIFTY…". */
  prompt: string;
}

export const HELLA_AGENT: ChatAgent = {
  name: 'Hella',
  mark: 'H',
  tagline: 'Soft-spoken guide · chats kept 7 days',
  reading: 'Hella is reading the market…',
  thinking: 'Hella is thinking…',
  prompt: 'Ask Hella about'
};

export const STRYX_AGENT: ChatAgent = {
  name: 'STRYX',
  mark: 'S',
  tagline: 'Trade calls · chats kept 7 days',
  reading: 'STRYX is hunting the setup…',
  thinking: 'STRYX is on it…',
  prompt: 'Ask STRYX for a call on'
};
