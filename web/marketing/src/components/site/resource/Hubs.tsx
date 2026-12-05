import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { SitePage } from '../../../site/pages';
import { GUIDE_SLUGS, METHOD_SLUGS, TERM_SLUGS, VENDOR_SLUGS, compareReviewed, glossaryReviewed, guidesReviewed, termCopy } from '../../../site/resources';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';
import { CtaBand, SectionHead } from '../page/Sections';
import { PageCards, ResHero } from './parts';

export function CompareHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const r = getT(locale, 'resKit');
  const pages = getT(locale, 'pages');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={pages('compare.title')} answer={r('compareLede')} reviewed={compareReviewed(locale)} />
      <section className="s-section" aria-labelledby="h-methods">
        <div className="s-container">
          <SectionHead id="h-methods" title={r('compareMethods')} />
          <PageCards locale={locale} ids={METHOD_SLUGS.map((s) => `compare-${s}`)} />
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="h-vendors">
        <div className="s-container">
          <SectionHead id="h-vendors" title={r('compareVendors')} lede={r('compareVendorsLede')} />
          <PageCards locale={locale} ids={VENDOR_SLUGS.map((s) => `compare-${s}`)} />
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}

export function GuidesHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const r = getT(locale, 'resKit');
  const pages = getT(locale, 'pages');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={pages('guides.title')} answer={r('guidesLede')} reviewed={guidesReviewed(locale)} />
      <section className="s-section" aria-labelledby="h-guides">
        <div className="s-container">
          <SectionHead id="h-guides" title={r('guidesFirst')} />
          <PageCards locale={locale} ids={GUIDE_SLUGS.map((s) => `guides-${s}`)} />
          <p className="s-res-note">{r('guidesSoon')}</p>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}

export function GlossaryHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const r = getT(locale, 'resKit');
  const pages = getT(locale, 'pages');
  const terms = TERM_SLUGS.map((slug) => ({ slug, c: termCopy(slug, locale)! }))
    .sort((a, b) => stripTerm(a.c.term).localeCompare(stripTerm(b.c.term), locale));
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={pages('glossary.title')} answer={r('glossaryLede')} reviewed={glossaryReviewed(locale)} />
      <section className="s-section" aria-labelledby="h-terms">
        <div className="s-container s-res-col s-res-col-wide">
          <SectionHead id="h-terms" title={r('glossaryTerms')} />
          <dl className="s-res-terms">
            {terms.map(({ slug, c }, i) => (
              <Reveal key={slug} className="s-res-term" delay={(i % 4) * 40}>
                <dt><Link href={pathFor(locale, `glossary/${slug}`)}>{c.term}</Link> <bdi className="s-res-alt-inline" lang={locale === 'ar' ? 'en' : 'ar'}>{c.alt}</bdi></dt>
                <dd><Rich text={c.definition} /></dd>
              </Reveal>
            ))}
          </dl>
          <p className="s-res-note">{r('glossaryMore')}</p>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
const stripTerm = (s: string) => s.replace(/<\/?bdi>/g, '').replace(/^ال/, '');
