import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { Source } from '../../../site/resources';
import { pageById, type SitePage } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';

/** Hero for resource pages: breadcrumb, icon, H1, answer box and the dated "last reviewed" line. */
export function ResHero({ locale, page, eyebrow, h1, answer, reviewed }: {
  locale: Locale; page: SitePage; eyebrow?: string; h1: string; answer: string; reviewed?: string;
}) {
  const r = getT(locale, 'resKit');
  return (
    <section className="s-hero">
      <div className="s-container">
        <Breadcrumbs locale={locale} page={page} />
        <Reveal className="s-hero-body s-res-hero">
          <span className="s-eyebrow s-eyebrow-row"><Icon name={page.icon} />{eyebrow ?? getT(locale, 'pages')(`${page.id}.title`)}</span>
          <h1 className="s-h1"><Rich text={h1} /></h1>
          <p className="s-lede s-res-answer"><Rich text={answer} /></p>
          {reviewed && <p className="s-reviewed">{r('reviewed')} <bdi dir="ltr">{reviewed}</bdi></p>}
        </Reveal>
      </div>
    </section>
  );
}

/** Link to the page we read, with the date we read it. */
export function SourceLink({ locale, source }: { locale: Locale; source: Source }) {
  const r = getT(locale, 'resKit');
  return (
    <span className="s-res-src">
      <a href={source.url} target="_blank" rel="noopener noreferrer">
        {source.label}<Icon name="external" className="s-obl-ext" /><span className="s-sr">{getT(locale, 'pageKit')('newTab')}</span>
      </a>
      <span className="s-res-date">{r('accessed')} <bdi dir="ltr">{source.accessed}</bdi></span>
    </span>
  );
}

export function SourceList({ locale, sources, id }: { locale: Locale; sources: Source[]; id: string }) {
  const r = getT(locale, 'resKit');
  return (
    <section className="s-section" aria-labelledby={id}>
      <div className="s-container s-res-col">
        <h2 className="s-h2" id={id}>{r('sources')}</h2>
        <p className="s-res-note">{r('sourcesNote')}</p>
        <ol className="s-res-sources">
          {sources.map((s) => <li key={s.url}><SourceLink locale={locale} source={s} /></li>)}
        </ol>
      </div>
    </section>
  );
}

/** A grid of cards linking to resource pages by page id. */
export function PageCards({ locale, ids, desc }: { locale: Locale; ids: string[]; desc?: (id: string) => string }) {
  const pages = getT(locale, 'pages');
  return (
    <ul className="s-cards s-cards-wide">
      {ids.map((id, i) => {
        const page = pageById(id);
        if (!page) return null;
        return (
          <Reveal as="li" key={id} delay={(i % 3) * 60}>
            <Link className="s-link-card" href={pathFor(locale, page.path)}>
              <span className="s-link-card-icon"><Icon name={page.icon} /></span>
              <span className="s-link-card-title">{pages(`${id}.title`)}</span>
              <span className="s-link-card-desc">{desc ? desc(id) : pages(`${id}.description`)}</span>
            </Link>
          </Reveal>
        );
      })}
    </ul>
  );
}
