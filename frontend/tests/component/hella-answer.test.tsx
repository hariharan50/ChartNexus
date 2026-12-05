import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import AnswerView from '../../app/routes/terminal/ai-console/agent/AnswerView';
import { groupChats } from '../../app/routes/terminal/ai-console/agent/ChatSidebar';
import { newChat } from '../../app/lib/contexts/signals/chat-store';

/** Hella's answer view: the trade card and markdown, rendered without raw HTML. */

describe('AnswerView', () => {
  it('renders the trade block as a card', () => {
    render(
      <AnswerView
        streaming={false}
        text={[
          '```trade',
          'bias: SELL',
          'conviction: High',
          'instrument: SENSEX',
          'entry: 85,400',
          'stop: 85,650',
          'target: 84,900',
          'risk_reward: 1 : 2',
          'timeframe: Intraday',
          '```',
          '### Why',
          '- Calls writing at 85,500'
        ].join('\n')}
      />
    );
    const card = screen.getByRole('region', { name: 'Trade idea' });
    expect(within(card).getByText('Sell')).toBeInTheDocument();
    expect(within(card).getByText('High conviction')).toBeInTheDocument();
    expect(within(card).getByText('85,650')).toBeInTheDocument();
    expect(within(card).getByText('1 : 2')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Why' })).toBeInTheDocument();
    expect(screen.getByRole('listitem')).toHaveTextContent('Calls writing at 85,500');
  });

  it('never renders model HTML as markup', () => {
    const { container } = render(
      <AnswerView streaming={false} text={'<img src=x onerror="alert(1)"> [bad](javascript:x)'} />
    );
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('a')).toBeNull();
  });

  it('shows a placeholder while the trade block streams', () => {
    render(<AnswerView streaming text={'```trade\nbias: BUY\n'} />);
    expect(screen.getByRole('status')).toHaveTextContent('Building the trade card');
  });
});

describe('groupChats', () => {
  it('groups by IST day', () => {
    const at = (day: string) => ({ ...newChat('NIFTY'), day });
    const groups = groupChats([at('2026-12-05'), at('2026-12-04'), at('2026-12-01')], '2026-12-05');
    expect(groups.map((g) => g.label)).toEqual(['Today', 'Yesterday', 'Earlier this week']);
  });
});

describe('TradeCard tiles', () => {
  it('moves a bracketed condition under the number', () => {
    render(
      <AnswerView
        streaming={false}
        text={'```trade\nbias: BUY\nentry: 79,530 – 79,560 (on a break above 79,560)\n```'}
      />
    );
    expect(screen.getByText('on a break above 79,560')).toBeInTheDocument();
  });
});
