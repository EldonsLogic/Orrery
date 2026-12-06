import type { Locale } from '../../../i18n';
import type { FactsCopy } from '../../../site/resources';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';
import { CtaBand, SectionHead } from '../page/Sections';
import { ResHero, SourceLink } from './parts';

export function FactsView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: FactsCopy }) {
  const r = getT(locale, 'resKit');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      {copy.groups.map((g, gi) => (
        <section key={g.title} className={gi % 2 ? 's-section s-section-band' : 's-section'} aria-labelledby={`f-${gi}`}>
          <div className="s-container s-res-col s-res-col-wide">
            <SectionHead id={`f-${gi}`} title={g.title} />
            <Reveal>
              <dl className="s-res-facts">
                {g.rows.map((row) => (
                  <div key={row.label} className="s-res-fact">
                    <dt>{row.label}</dt>
                    <dd><Rich text={row.value} />{row.source && <><br /><SourceLink locale={locale} source={row.source} /></>}</dd>
                  </div>
                ))}
              </dl>
            </Reveal>
          </div>
        </section>
      ))}
      <section className="s-section" aria-labelledby="f-not">
        <div className="s-container s-res-col">
          <SectionHead id="f-not" title={copy.notYet.title} />
          <ul className="s-res-list">{copy.notYet.items.map((x) => <li key={x}><Rich text={x} /></li>)}</ul>
          <p className="s-res-note">{r('factsNote')}</p>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
