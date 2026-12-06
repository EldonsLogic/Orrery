import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { GuideCopy } from '../../../site/resources';
import type { SitePage } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
import { absolute, breadcrumbLd, pathFor } from '../../../site/seo';
import { SITE_NAME } from '../../../site/config';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';
import { CtaBand, Faq, SectionHead, faqLd } from '../page/Sections';
import { PageCards, ResHero, SourceList } from './parts';

const articleLd = (locale: Locale, page: SitePage, c: GuideCopy) => ({
  '@context': 'https://schema.org', '@type': 'Article', headline: stripRich(c.h1), description: stripRich(c.metaDescription),
  inLanguage: locale, dateModified: c.reviewed, mainEntityOfPage: absolute(pathFor(locale, page.path)),
  author: { '@type': 'Organization', name: SITE_NAME }, publisher: { '@type': 'Organization', name: SITE_NAME },
});

export function GuideView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: GuideCopy }) {
  const r = getT(locale, 'resKit');
  const pages = getT(locale, 'pages');
  const siblings = ['zatca-phase-2', 'uae-e-invoicing', 'egypt-e-invoice-and-e-receipt', 'moving-from-spreadsheets']
    .map((s) => `guides-${s}`).filter((id) => id !== page.id).slice(0, 2);
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={articleLd(locale, page, copy)} />
      <JsonLd data={faqLd(copy.faq)} />
      <ResHero locale={locale} page={page} eyebrow={pages('guides.title')} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      <section className="s-section" aria-label={r('contents')}>
        <div className="s-container s-res-article">
          <nav className="s-res-toc" aria-label={r('contents')}>
            <h2 className="s-eyebrow">{r('contents')}</h2>
            <ol>
              {copy.sections.map((s) => <li key={s.id}><a href={`#${s.id}`}>{s.heading}</a></li>)}
              <li><a href="#s-example">{copy.example.title}</a></li>
              <li><a href="#s-country">{r('countryNotes')}</a></li>
              {copy.sources.length > 0 && <li><a href="#s-sources">{r('sources')}</a></li>}
            </ol>
          </nav>
          <div className="s-res-prose">
            {copy.sections.map((s) => (
              <section key={s.id} aria-labelledby={s.id}>
                <h2 className="s-h2" id={s.id}>{s.heading}</h2>
                <p className="s-res-body"><Rich text={s.body} /></p>
                {s.steps && <ol className="s-res-steps">{s.steps.map((x) => <li key={x}><Rich text={x} /></li>)}</ol>}
              </section>
            ))}
            <section aria-labelledby="s-example">
              <h2 className="s-h2" id="s-example">{copy.example.title}</h2>
              <p className="s-res-body"><Rich text={copy.example.intro} /></p>
              <Reveal className="s-sample">
                <div className="s-sample-head"><span className="s-badge">{r('workedExample')}</span></div>
                <dl className="s-sample-rows">
                  {copy.example.rows.map((row, i) => (
                    <div key={row.label} className="s-sample-row" data-total={i === copy.example.rows.length - 1}>
                      <dt>{row.label}</dt><dd className="s-num" dir="ltr">{row.value}</dd>
                    </div>
                  ))}
                </dl>
              </Reveal>
              <p className="s-res-note"><Rich text={copy.example.note} /></p>
            </section>
            <section aria-labelledby="s-country">
              <h2 className="s-h2" id="s-country">{r('countryNotes')}</h2>
              <table className="s-table s-res-table">
                <caption className="s-sr">{r('countryNotes')}</caption>
                <thead><tr><th scope="col">{getT(locale, 'pageKit')('country')}</th><th scope="col">{r('note')}</th></tr></thead>
                <tbody>
                  {copy.countryNotes.map((n) => <tr key={n.country}><th scope="row">{n.country}</th><td><Rich text={n.text} /></td></tr>)}
                </tbody>
              </table>
            </section>
          </div>
        </div>
      </section>
      {copy.sources.length > 0 && <SourceList locale={locale} sources={copy.sources} id="s-sources" />}
      <Faq locale={locale} items={copy.faq} />
      <section className="s-section s-section-band" aria-labelledby="s-rel">
        <div className="s-container">
          <SectionHead id="s-rel" title={r('related')} />
          <ul className="s-chips">
            {copy.related.map((slug) => {
              const id = `modules-${slug}`;
              return <li key={slug}><Link className="s-mod-chip" href={pathFor(locale, `modules/${slug}`)}><Icon name="check" />{pages(`${id}.title`)}</Link></li>;
            })}
          </ul>
          <div className="s-res-gap"><PageCards locale={locale} ids={siblings} /></div>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
