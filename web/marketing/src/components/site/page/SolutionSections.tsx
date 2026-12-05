import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { SolutionCopy } from '../../../site/content';
import { pageById, type SitePage } from '../../../site/pages';
import { neighbours, solutionSetOf } from '../../../site/solutions';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from './Rich';
import { SectionHead } from './Sections';
import { StatusMark } from './StatusMark';

/** Module cards: each says why the module is in this Blueprint. The cards assemble (fade, rise, settle) once the grid enters view. */
export function BlueprintCards({ locale, blueprint }: { locale: Locale; blueprint: SolutionCopy['blueprint'] }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section" aria-labelledby="s-bp">
      <div className="s-container">
        <SectionHead id="s-bp" title={kit('blueprintTitle')} lede={blueprint.intro} />
        <Reveal as="div" className="s-bp">
          <ul className="s-bp-grid">
            {blueprint.modules.map((m, i) => {
              const page = pageById(`modules-${m.slug}`);
              if (!page) return null;
              return (
                <li key={m.slug} className="s-bp-card" style={{ '--i': i } as React.CSSProperties}>
                  <Link className="s-link-card" href={pathFor(locale, page.path)}>
                    <span className="s-link-card-icon"><Icon name={page.icon} /></span>
                    <span className="s-link-card-title">{pages(`${page.id}.title`)}</span>
                    <span className="s-link-card-desc"><Rich text={m.why} /></span>
                    <span className="s-bp-open">{kit('viewModule')}<Icon name="arrow" className="s-bp-arrow" /></span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </Reveal>
      </div>
    </section>
  );
}

export function MonthInLife({ locale, steps }: { locale: Locale; steps: SolutionCopy['monthInLife'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-month">
      <div className="s-container s-narrow-wide">
        <SectionHead id="s-month" title={kit('monthTitle')} />
        <p className="s-legend"><StatusMark state="solid" className="s-legend-mark" />{kit('approvalNote')}</p>
        <ol className="s-timeline">
          {steps.map((s, i) => (
            <Reveal as="li" key={s.title} className="s-tl-item" delay={60}>
              <span className="s-tl-dot">{i + 1}</span>
              <div className="s-tl-body">
                <h3 className="s-h3"><Rich text={s.title} /></h3>
                <p><Rich text={s.body} /></p>
              </div>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

export function RulesAndChecklist({ locale, rules, checklist }: { locale: Locale; rules: string[]; checklist: string[] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-rules">
      <div className="s-container s-two-col">
        <div>
          <SectionHead id="s-rules" title={kit('rulesTitle')} />
          <ul className="s-controls s-controls-stack">
            {rules.map((r, i) => (
              <Reveal as="li" key={r} className="s-control" delay={i * 70}>
                <StatusMark state="half" className="s-control-mark" />
                <p><Rich text={r} /></p>
              </Reveal>
            ))}
          </ul>
        </div>
        <div>
          <SectionHead id="s-golive" title={kit('beforeGoLiveTitle')} />
          <ul className="s-checklist" aria-labelledby="s-golive">
            {checklist.map((c, i) => (
              <Reveal as="li" key={c} className="s-check" delay={i * 70}>
                <span className="s-check-box" aria-hidden="true"><Icon name="check" /></span>
                <span><Rich text={c} /></span>
              </Reveal>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}

/** Previous and next page within the same group (industries or roles). */
export function SolutionNav({ locale, page }: { locale: Locale; page: SitePage }) {
  const n = neighbours(page);
  const set = solutionSetOf(page);
  if (!n || !set) return null;
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <nav className="s-prevnext" aria-label={kit(set === 'industry' ? 'industriesNav' : 'rolesNav')}>
      <Link className="s-pn s-pn-prev" href={pathFor(locale, n.prev.path)} rel="prev">
        <span className="s-pn-dir"><Icon name="arrow" className="s-pn-arrow" />{kit('previous')}</span>
        <span className="s-pn-title">{pages(`${n.prev.id}.title`)}</span>
      </Link>
      <Link className="s-pn s-pn-next" href={pathFor(locale, n.next.path)} rel="next">
        <span className="s-pn-dir">{kit('next')}<Icon name="arrow" className="s-pn-arrow" /></span>
        <span className="s-pn-title">{pages(`${n.next.id}.title`)}</span>
      </Link>
    </nav>
  );
}
