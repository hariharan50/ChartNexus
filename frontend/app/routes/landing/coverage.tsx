import { cx } from '$shared/ui/cx';
import { IconCheck, IconCross } from './components/icons';
import { COVERAGE, COVERAGE_MATRIX, LIVE_VS_SOON } from './content';
import s from './route.module.css';
import type { Route } from './+types/coverage';

export const meta: Route.MetaFunction = () => [
  { title: 'Coverage · ChartNexus' },
  {
    name: 'description',
    content:
      'The ChartNexus tools that are live today across options, volatility, futures and flows, ' +
      'the instruments they cover, and what is still coming.'
  }
];

export default function Coverage() {
  return (
    <section className={s.pageIntro}>
      <div className={s.shell}>
        <div className={s.sectionHead}>
          <p className={s.eyebrow}>What you can read today</p>
          <h1 className={s.h2}>The tools that are live, not a roadmap.</h1>
          <p className={s.lead}>
            These modules work right now — on simulated data before you connect anything, on your
            own broker feed after. The few tools still in progress are labelled “coming soon” inside
            the app rather than promised here.
          </p>
        </div>

        <div className={s.rows}>
          {COVERAGE.map((label, i) => (
            <div key={label} className={s.row}>
              <span className={cx(s.rowNum, 'cn-numeric')}>{i + 1}</span>
              <span className={s.rowLabel}>{label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Instrument matrix — the option indices and the stock universe. */}
      <div className={s.section}>
        <div className={s.shell}>
          <div className={s.sectionHead}>
            <p className={s.eyebrow}>Instruments</p>
            <h2 className={s.h2}>Every F&amp;O index and stock.</h2>
            <p className={s.lead}>
              200+ contracts from the exchange catalog. The live chain works for all of them; the
              intraday history behind the series charts is captured for every index. Lot sizes are
              read from your broker each morning, so an exchange revision reaches the app on its
              own.
            </p>
          </div>

          <div className={s.specWrap}>
            <table className={s.specTable}>
              <thead>
                <tr>
                  <th scope="col">Instrument</th>
                  <th scope="col">Lot size</th>
                  <th scope="col">Expiry</th>
                  <th scope="col">What you get</th>
                </tr>
              </thead>
              <tbody>
                {COVERAGE_MATRIX.map((r) => (
                  <tr key={r.index}>
                    <th scope="row">{r.index}</th>
                    <td className="cn-numeric">{r.lot}</td>
                    <td>{r.expiry}</td>
                    <td>{r.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Live now vs. honestly-labelled coming-soon — no roadmap promises. */}
      <div className={s.section}>
        <div className={s.shell}>
          <div className={s.sectionHead}>
            <p className={s.eyebrow}>Honest about the edges</p>
            <h2 className={s.h2}>What’s live, and what isn’t — yet.</h2>
            <p className={s.lead}>
              The tools on the left work now. The ones on the right are placeholders labelled
              “coming soon” inside the app; they are not promised here as available.
            </p>
          </div>

          <div className={s.compare}>
            <div className={s.compareCol}>
              <p className={s.compareTitle}>
                Live today
                <span className={cx(s.tag, s.now)}>Working</span>
              </p>
              <ul className={cx(s.compareList, s.yes)}>
                {LIVE_VS_SOON.live.map((item) => (
                  <li key={item}>
                    <IconCheck />
                    {item}
                  </li>
                ))}
              </ul>
            </div>

            <div className={cx(s.compareCol, s.soon)}>
              <p className={s.compareTitle}>
                Not available yet
                <span className={cx(s.tag, s.later)}>Coming soon</span>
              </p>
              <ul className={cx(s.compareList, s.no)}>
                {LIVE_VS_SOON.soon.map((item) => (
                  <li key={item}>
                    <IconCross />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
