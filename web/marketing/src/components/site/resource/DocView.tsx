import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { DocCopy, DocSection } from '../../../site/docs';
import { liveLegalSlugs } from '../../../site/legal-state';
import { pageById, type SitePage } from '../../../site/pages';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { Rich } from '../page/Rich';
import { CtaBand } from '../page/Sections';
import { PageCards, ResHero } from './parts';

function Section({ locale, s }: { locale: Locale; s: DocSection }) {
  return (
    <section className="s-doc-section" aria-labelledby={`d-${s.id}`}>
      <h2 className="s-h3" id={`d-${s.id}`}><Rich text={s.heading} /></h2>
      {s.body?.map((p) => <p key={p} className="s-res-body"><Rich text={p} /></p>)}
      {s.list && <ul className="s-res-list">{s.list.map((x) => <li key={x}><Rich text={x} /></li>)}</ul>}
      {s.downloads && (
        <>
          <div className="s-doc-logo">
            <img className="s-doc-logo-light" src="/brand/lockup-primary.svg" alt="Seshna" width="643" height="160" />
            <img className="s-doc-logo-dark" src="/brand/lockup-dark.svg" alt="Seshna" width="843" height="360" />
          </div>
          <ul className="s-doc-links">
            {s.downloads.map((d) => (
              <li key={d.file}><a href={`/brand/${d.file}`} download><Rich text={d.label} /></a></li>
            ))}
          </ul>
        </>
      )}
      {s.links && (
        <ul className="s-doc-links">
          {s.links.map((l) => {
            const target = pageById(l.page);
            return target && <li key={l.page}><Link href={pathFor(locale, target.path)}><Rich text={l.label} /></Link></li>;
          })}
        </ul>
      )}
    </section>
  );
}

/** A plain reading page: about, partners, press and the legal pages. Sections that name a gap are left out. */
export function DocView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: DocCopy }) {
  const draft = copy.draft && !liveLegalSlugs().some((s) => page.path === `legal/${s}`) ? copy.draft : undefined;
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      <div className="s-section">
        <div className="s-container s-res-col s-doc">
          {draft && <p className="s-note" role="note"><strong>{draft}</strong></p>}
          {copy.sections.filter((s) => !s.gap).map((s) => <Section key={s.id} locale={locale} s={s} />)}
        </div>
      </div>
      {page.group === 'company' && <CtaBand locale={locale} />}
    </main>
  );
}

/** The legal hub: cards for the legal pages that are live. */
export function LegalHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const t = getT(locale, 'pages');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <ResHero locale={locale} page={page} h1={t(`${page.id}.title`)} answer={t(`${page.id}.description`)} />
      <div className="s-section">
        <div className="s-container"><PageCards locale={locale} ids={liveLegalSlugs().map((x) => `legal-${x}`)} /></div>
      </div>
    </main>
  );
}
