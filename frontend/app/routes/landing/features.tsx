import { cx } from '$shared/ui/cx';
import { Icon, IconCheck, IconLock } from './components/icons';
import { FEATURES, MODULE_DETAILS, MODULE_GROUPS } from './content';
import s from './route.module.css';
import type { Route } from './+types/features';

export const meta: Route.MetaFunction = () => [
  { title: 'Features · ChartNexus' },
  {
    name: 'description',
    content:
      'Options Lab, volatility and straddles, Future Lab with FII/DII flows, Trade Buddy level ' +
      'alerts and the AI Console — every module, and provenance on every number.'
  }
];

export default function Features() {
  return (
    <section className={s.pageIntro}>
      <div className={s.shell}>
        <div className={s.sectionHead}>
          <p className={s.eyebrow}>What you get</p>
          <h1 className={s.h2}>Everything the chain says, already worked out.</h1>
          <p className={s.lead}>
            ChartNexus is built for reading the market — chain structure, positioning, volatility
            and the futures board — not for placing orders. Every module runs on simulated data
            until you connect a broker, and labels its own provenance.
          </p>
        </div>

        <div className={cx(s.grid, s.gridFeatures)}>
          {FEATURES.map((feature) => (
            <article key={feature.title} className={s.card}>
              <span className={s.tile}>
                <Icon name={feature.glyph} />
              </span>
              <h3 className={s.cardTitle}>{feature.title}</h3>
              <p className={s.cardBody}>{feature.body}</p>
            </article>
          ))}
        </div>
      </div>

      {/* Deep-dive, desk by desk: one paragraph per module plus the concrete
          things it draws on screen. Each group's id is the anchor the Home
          page's "four desks" cards link to. */}
      {MODULE_GROUPS.map((group) => (
        <div key={group.id} id={group.id} className={cx(s.section, s.anchor)}>
          <div className={s.shell}>
            <div className={s.sectionHead}>
              <p className={s.eyebrow}>{group.eyebrow}</p>
              <h2 className={s.h2}>{group.title}</h2>
              <p className={s.lead}>{group.lead}</p>
            </div>

            <div className={s.deepGrid}>
              {MODULE_DETAILS.filter((mod) => mod.group === group.id).map((mod) => (
                <article key={mod.title} className={s.deepRow}>
                  <div>
                    <div className={s.deepHead}>
                      <span className={s.tile}>
                        <Icon name={mod.glyph} />
                      </span>
                      <h3>{mod.title}</h3>
                    </div>
                    <p className={s.deepBody}>{mod.body}</p>
                  </div>
                  <ul className={s.deepPoints}>
                    {mod.points.map((point) => (
                      <li key={point}>
                        <IconCheck />
                        {point}
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </div>
        </div>
      ))}

      {/* Provenance callout — the promise that ties every module together. */}
      <div className={s.section}>
        <div className={s.shell}>
          <div className={s.callout}>
            <span className={s.calloutIcon}>
              <IconLock />
            </span>
            <div>
              <h3>Provenance on every number</h3>
              <p>
                Each figure declares whether it is live, cached, last-good or simulated — and how
                old it is. Degraded data is labelled, never hidden, so a stale number can never pass
                for a fresh one.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
