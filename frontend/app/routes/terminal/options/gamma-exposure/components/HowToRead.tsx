import s from './Insights.module.css';

const SECTIONS: { head: string; lines: string[] }[] = [
  {
    head: 'What GEX measures',
    lines: [
      'How much option hedgers must buy or sell the index to stay hedged as it moves.',
      'Per strike: gamma × open interest × spot² × 1%, in crore per 1% move.',
      'It sets the kind of day (pinned or trending), not the direction.'
    ]
  },
  {
    head: 'The levels',
    lines: [
      'Call Wall: biggest call gamma, tends to cap rallies.',
      'Put Wall: biggest put gamma, support that speeds the fall if it breaks.',
      'Gamma Flip: where the whole book turns from damping to amplifying.',
      'Pin Strike: the busiest strike, defended hardest on expiry day.'
    ]
  },
  {
    head: 'The two regimes',
    lines: [
      'Above the flip (positive): range, mean reversion, falling IV.',
      'Below the flip (negative): trends, follow-through, rising IV.',
      'A flip crossing changes the type of day: treat it as a regime alert.'
    ]
  },
  {
    head: 'Expiry day',
    lines: [
      'ATM gamma is many times what it was early in the week.',
      'Big gamma at one strike pins price there.',
      'A wall breaking after 1:30 pm can trigger a squeeze as writers cover.'
    ]
  },
  {
    head: 'The India caveat',
    lines: [
      'The standard sign assumes dealers long calls and short puts (US habit).',
      'In NIFTY and SENSEX, writers are often short both sides: switch to "India writers" to see the strikes they defend.',
      'Use the walls and pin with confidence; treat the regime as a guide.'
    ]
  },
  {
    head: 'Daily workflow',
    lines: [
      'Before the open: mark the walls, the flip and the pin.',
      'Decide the regime: spot above or below the flip.',
      'Check PCR, Max Pain and VIX; time entries with price action.',
      'Recheck through the day: the walls move as open interest shifts.'
    ]
  }
];

/** A short guide to reading the page, in our own words. */
export default function HowToRead() {
  return (
    <details className={`${s.panel} ${s.howTo}`}>
      <summary className={s.howToSummary}>How to read Gamma Exposure</summary>
      <div className={s.howToBody}>
        {SECTIONS.map((section) => (
          <div key={section.head}>
            <h4 className={s.howToHead}>{section.head}</h4>
            <ul className={s.howToList}>
              {section.lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <p className={s.caveat}>
        Educational analysis, not investment advice. Common mistakes: counting the lot size twice
        (open interest here is already in units), trusting far-OTM strikes with poor IV, and using
        GEX alone as a buy or sell signal.
      </p>
    </details>
  );
}
