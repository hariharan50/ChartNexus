import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';
import { hellaChats } from '../../app/lib/contexts/signals/chat-store';
import ChatApp from '../../app/routes/terminal/ai-console/agent/ChatApp';
import { STRYX_AGENT } from '../../app/routes/terminal/ai-console/agent/chat-agent';

/** With no live broker, the agent page asks the user to connect one instead of chatting. */

function renderApp(liveData: boolean) {
  const stream = vi.fn();
  render(
    <MemoryRouter>
      <ChatApp
        userId="u-live-test"
        name="Test"
        agent={STRYX_AGENT}
        info="stryx"
        subtitle="sub"
        intro="intro"
        suggestions={['Any setup right now?']}
        store={hellaChats}
        stream={stream}
        offline={false}
        liveData={liveData}
        initialSymbol="NIFTY"
      />
    </MemoryRouter>
  );
  return stream;
}

describe('ChatApp without live data', () => {
  it('shows the connect-your-broker notice and no composer', () => {
    const stream = renderApp(false);
    expect(screen.getByText('Connect your broker for live data')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Settings → Broker' })).toHaveAttribute(
      'href',
      '/settings/broker'
    );
    expect(screen.queryByRole('textbox', { name: 'Ask STRYX' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Any setup right now?' })).toBeNull();
    expect(stream).not.toHaveBeenCalled();
  });

  it('shows the composer when the broker is live', () => {
    renderApp(true);
    expect(screen.getByRole('textbox', { name: 'Ask STRYX' })).toBeInTheDocument();
  });
});
