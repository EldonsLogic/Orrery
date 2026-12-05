import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { CompareCopy } from '../../../site/resources';
import type { SitePage } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { Rich } from '../page/Rich';
import { CtaBand, Faq, SectionHead, faqLd } from '../page/Sections';
import { StatusMark } from '../page/StatusMark';
import { ResHero, SourceLink } from './parts';

export function CompareView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: CompareCopy }) {
  const r = getT(locale, 'resKit');
  const other = copy.name;
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <ResHero locale={locale} page={page} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      <section className="s-section" aria-labelledby="s-who">
        <div className="s-container s-res-col">
          <SectionHead id="s-who" title={r('whoFor')} />
          <p className="s-res-body"><Rich text={copy.whoFor} /></p>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="s-table">
        <div className="s-container">
          <SectionHead id="s-table" title={r('sideBySide')} lede={copy.basis} />
          <Reveal>
            <table className="s-table s-res-table">
              <caption className="s-sr">{r('sideBySide')}</caption>
              <thead>
                <tr>
                  <th scope="col">{r('topic')}</th>
                  <th scope="col"><bdi>Seshna</bdi></th>
                  <th scope="col"><Rich text={other} /></th>
                  <th scope="col">{r('source')}</th>
                </tr>
              </thead>
              <tbody>
                {copy.rows.map((row) => (
                  <tr key={row.label}>
                    <th scope="row">{row.label}</th>
                    <td data-label="Seshna"><Rich text={row.seshna} /></td>
                    <td data-label={stripRich(other)}><Rich text={row.other} /></td>
                    <td data-label={r('source')}>{row.source ? <SourceLink locale={locale} source={row.source} /> : <span className="s-res-date">{r('ourView')}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Reveal>
          <p className="s-res-note">{r('tableNote')}</p>
        </div>
      </section>
      <section className="s-section" aria-labelledby="s-pricing">
        <div className="s-container s-res-col">
          <SectionHead id="s-pricing" title={r('pricing')} />
          <p className="s-res-body"><Rich text={copy.pricing} /></p>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="s-fit">
        <div className="s-container">
          <SectionHead id="s-fit" title={r('fitTitle')} />
          <div className="s-res-fit">
            <Reveal className="s-res-fit-col">
              <h3 className="s-h3"><StatusMark state="solid" className="s-res-mark" /><span><bdi>Seshna</bdi>: {r('fitIf')}</span></h3>
              <ul>{copy.fitSeshna.map((x) => <li key={x}><Rich text={x} /></li>)}</ul>
            </Reveal>
            <Reveal className="s-res-fit-col" delay={80}>
              <h3 className="s-h3"><StatusMark state="outline" className="s-res-mark" /><span><Rich text={other} />: {r('fitIf')}</span></h3>
              <ul>{copy.fitOther.map((x) => <li key={x}><Rich text={x} /></li>)}</ul>
            </Reveal>
          </div>
        </div>
      </section>
      <section className="s-section" aria-labelledby="s-moving">
        <div className="s-container s-res-col">
          <SectionHead id="s-moving" title={r('moving')} />
          <ol className="s-res-steps">{copy.moving.map((x) => <li key={x}><Rich text={x} /></li>)}</ol>
          <p className="s-res-note"><Link href={pathFor(locale, 'guides/moving-from-spreadsheets')}>{getT(locale, 'pages')('guides-moving-from-spreadsheets.title')}</Link></p>
        </div>
      </section>
      <Faq locale={locale} items={copy.faq} />
      <CtaBand locale={locale} />
    </main>
  );
}
