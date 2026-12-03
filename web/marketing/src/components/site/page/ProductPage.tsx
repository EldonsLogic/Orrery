import type { Locale } from '../../../i18n';
import type { ProductCopy } from '../../../site/content';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { PageHero } from './Hero';
import { Showcase } from './ExtraSections';
import { ModuleGroups } from './ModuleGroups';
import { Rich } from './Rich';
import { CtaBand, SectionHead, ThreeColumns } from './Sections';
import { Reveal } from '../Reveal';

const SECONDARY: Record<string, string> = { platform: 'how-it-works', 'how-it-works': 'sesh', sesh: 'how-it-works' };

/** The Nuqta S mark as hero art: two halves slide together once, then rest. Transform only. */
export function MarkArt({ labels }: { labels: string[] }) {
  return (
    <div className="s-art" aria-hidden="true">
      <svg viewBox="0 0 256 256" className="s-art-mark" focusable="false">
        <path className="s-art-a" d="M40.82 103.18 L128 16 L177.64 65.64 L90.45 152.82 A35.1 35.1 0 0 1 40.82 103.18 Z" />
        <path className="s-art-b" d="M215.18 152.82 L128 240 L78.36 190.36 L165.55 103.18 A35.1 35.1 0 0 1 215.18 152.82 Z" />
      </svg>
      <ul className="s-art-chips">{labels.map((l) => <li key={l}>{l}</li>)}</ul>
    </div>
  );
}

function Timeline({ sections }: { sections: ProductCopy['sections'] }) {
  return (
    <ol className="s-timeline">
      {sections.map((s, i) => (
        <Reveal as="li" key={s.heading} className="s-tl-item" delay={60}>
          <span className="s-tl-dot">{i + 1}</span>
          <div className="s-tl-body">
            <h3 className="s-h3"><Rich text={s.heading.replace(/^\d+\.\s*/, '')} /></h3>
            <p><Rich text={s.body} /></p>
          </div>
        </Reveal>
      ))}
    </ol>
  );
}

export function ProductPage({ locale, page, copy }: { locale: Locale; page: SitePage; copy: ProductCopy }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  const isTimeline = page.id === 'how-it-works';
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <PageHero locale={locale} page={page} eyebrow={pages(`${page.id}.title`)} h1={copy.h1} answer={copy.answer} secondary={SECONDARY[page.id]}>
        <MarkArt labels={[kit('drafts'), kit('computes'), kit('approves')]} />
      </PageHero>
      {page.id === 'sesh' && <ThreeColumns locale={locale} />}
      <section className="s-section" aria-label={kit(isTimeline ? 'timelineTitle' : 'whoDoesWhat')}>
        <div className="s-container s-narrow-wide">
          {isTimeline ? (
            <>
              <SectionHead title={kit('timelineTitle')} />
              <Timeline sections={copy.sections} />
            </>
          ) : (
            <ul className="s-features">
              {copy.sections.map((s, i) => (
                <Reveal as="li" key={s.heading} className="s-feature" delay={(i % 2) * 80}>
                  <h3 className="s-h3"><Rich text={s.heading} /></h3>
                  <p><Rich text={s.body} /></p>
                </Reveal>
              ))}
            </ul>
          )}
        </div>
      </section>
      {page.id === 'platform' && (copy.showcase ? (
        <Showcase locale={locale} groups={copy.showcase} />
      ) : (
        <section className="s-section s-section-band" aria-labelledby="s-mods">
          <div className="s-container">
            <SectionHead id="s-mods" title={kit('modulesTitle')} lede={kit('modulesLede')} />
            <ModuleGroups locale={locale} />
          </div>
        </section>
      ))}
      <CtaBand locale={locale} />
    </main>
  );
}
