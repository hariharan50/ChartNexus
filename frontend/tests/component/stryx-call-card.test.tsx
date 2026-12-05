import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import AnswerView from '../../app/routes/terminal/ai-console/agent/AnswerView';

/** STRYX's call card: status, instrument, levels and the why. */

describe('STRYX call card', () => {
  it('renders a LIVE call with its levels', () => {
    render(
      <AnswerView
        streaming={false}
        text={[
          '[STRYX CALL]',
          'Instrument: NIFTY 23100 PE',
          'Entry Style: Momentum',
          'Trigger: Break below 23,050',
          'Entry: 23,045',
          'SL: 23,090',
          'Target 1: 22,980',
          'Target 2: -',
          'Confidence: Medium',
          'Reasoning: Put OI building at 23,000.',
          'Status: LIVE'
        ].join('\n')}
      />
    );
    const card = screen.getByRole('region', { name: 'STRYX call' });
    expect(within(card).getByText('Live')).toBeInTheDocument();
    expect(within(card).getByText('Medium confidence')).toBeInTheDocument();
    expect(within(card).getByText('NIFTY 23100 PE')).toBeInTheDocument();
    expect(within(card).getByText('Momentum entry')).toBeInTheDocument();
    expect(within(card).getByText('23,090')).toBeInTheDocument();
    expect(within(card).getByText('22,980')).toBeInTheDocument();
    expect(within(card).queryByText('Target 2')).toBeNull();
    expect(within(card).getByText('Put OI building at 23,000.')).toBeInTheDocument();
  });

  it('renders NO TRADE without level tiles', () => {
    render(
      <AnswerView
        streaming={false}
        text={[
          '[STRYX CALL]',
          'Instrument: -',
          'Reasoning: Range-bound, no edge.',
          'Status: NO TRADE'
        ].join('\n')}
      />
    );
    const card = screen.getByRole('region', { name: 'STRYX call' });
    expect(within(card).getByText('No trade')).toBeInTheDocument();
    expect(within(card).getByText('No edge right now: stay flat.')).toBeInTheDocument();
    expect(within(card).queryByText('Entry')).toBeNull();
  });
});
