import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { TermCopy } from '../../../site/resources';
import type { SitePage } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
import { absolute, breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Rich } from '../page/Rich';
import { CtaBand, SectionHead } from '../page/Sections';
import { ResHero, SourceLink } from './parts';

export function TermView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: TermCopy }) {
  const r = getT(locale, 'resKit');
  const pages = getT(locale, 'pages');
  const other = locale === 'ar' ? 'en' : 'ar';
  const ld = {
    '@context': 'https://schema.org', '@type': 'DefinedTerm', name: stripRich(copy.term), description: stripRich(copy.definition),
    inLanguage: locale, url: absolute(pathFor(locale, page.path)),
    inDefinedTermSet: { '@type': 'DefinedTermSet', name: pages('glossary.title'), url: absolute(pathFor(locale, 'glossary')) },
  };
  const blocks: [string, string][] = [['why', copy.why], ['rule', copy.rule], ['example', copy.example]];
  if (copy.countries) blocks.push(['countries', copy.countries]);
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={ld} />
      <ResHero locale={locale} page={page} eyebrow={pages('glossary.title')} h1={copy.term} answer={copy.definition} reviewed={copy.source.accessed} />
      <section className="s-section" aria-label={copy.term}>
        <div className="s-container s-res-col">
          <p className="s-res-alt"><span>{r(other === 'ar' ? 'inArabic' : 'inEnglish')}</span> <bdi lang={other}>{copy.alt}</bdi></p>
          {blocks.map(([k, text]) => (
            <section key={k} className="s-res-block" aria-labelledby={`t-${k}`}>
              <h2 className="s-h3" id={`t-${k}`}>{r(`term_${k}`)}</h2>
              <p className="s-res-body"><Rich text={text} /></p>
            </section>
          ))}
          <section className="s-res-block" aria-labelledby="t-appears">
            <h2 className="s-h3" id="t-appears">{r('term_appears')}</h2>
            <ul className="s-chips">
              {copy.appears.map((slug) => (
                <li key={slug}><Link className="s-mod-chip" href={pathFor(locale, `modules/${slug}`)}><Icon name="check" />{pages(`modules-${slug}.title`)}</Link></li>
              ))}
            </ul>
          </section>
          <section className="s-res-block" aria-labelledby="t-src">
            <h2 className="s-h3" id="t-src">{r('sources')}</h2>
            <SourceLink locale={locale} source={copy.source} />
          </section>
          <p className="s-res-note"><Link href={pathFor(locale, 'glossary')}>{r('allTerms')}</Link></p>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
