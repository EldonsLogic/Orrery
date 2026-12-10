import Link from 'next/link';
import type { Locale } from '../../../i18n';
import { COUNTRY_CODES, COUNTRY_SLUG, type ModuleCopy } from '../../../site/content';
import { pageById } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { stripRich } from '../../../site/rich';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from './Rich';
import { StatusMark, type MarkState } from './StatusMark';

export function SectionHead({ id, title, lede }: { id?: string; title: string; lede?: string }) {
  return (
    <div className="s-sec-head">
      <h2 className="s-h2" id={id}><Rich text={title} /></h2>
      {lede && <p className="s-lede"><Rich text={lede} /></p>}
    </div>
  );
}

/** The assistant drafts / code computes / a person approves, with the status marks (progression: open, drafted, approved). */
export function ThreeColumns({ locale, steps }: { locale: Locale; steps?: ModuleCopy['threeSteps'] }) {
  const kit = getT(locale, 'pageKit');
  const cols: { key: string; mark: MarkState; label: string; body?: string }[] = [
    { key: 'drafts', mark: 'half', label: kit('drafts'), body: steps?.aiDrafts },
    { key: 'computes', mark: 'half', label: kit('computes'), body: steps?.codeComputes },
    { key: 'approves', mark: 'solid', label: kit('approves'), body: steps?.personApproves },
  ];
  return (
    <section className="s-section s-section-band" aria-labelledby="s-three">
      <div className="s-container">
        <SectionHead id="s-three" title={kit('whoDoesWhat')} />
        <ol className="s-three">
          {cols.map((c, i) => (
            <Reveal as="li" key={c.key} className="s-three-col" delay={i * 90}>
              <StatusMark state={c.mark} className="s-three-mark" />
              <h3 className="s-h3">{c.label}</h3>
              {c.body && <p><Rich text={c.body} /></p>}
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

export function CountryTable({ locale, countries }: { locale: Locale; countries: ModuleCopy['countries'] }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section" aria-labelledby="s-countries">
      <div className="s-container">
        <SectionHead id="s-countries" title={kit('countriesTitle')} />
        <Reveal>
          <table className="s-table">
            <thead><tr><th scope="col">{kit('country')}</th><th scope="col">{kit('whatChanges')}</th></tr></thead>
            <tbody>
              {COUNTRY_CODES.map((code) => (
                <tr key={code}>
                  <th scope="row">
                    <Link href={pathFor(locale, `countries/${COUNTRY_SLUG[code]}`)}>
                      <span className="s-code">{code}</span>{pages(`countries-${COUNTRY_SLUG[code]}.title`)}
                    </Link>
                  </th>
                  <td><Rich text={countries[code]} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Reveal>
      </div>
    </section>
  );
}

export function SampleCard({ locale, sample }: { locale: Locale; sample: ModuleCopy['sampleOutput'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-sample">
      <div className="s-container">
        <SectionHead id="s-sample" title={kit('sampleTitle')} />
        <Reveal className="s-sample">
          <div className="s-sample-head">
            <h3 className="s-h3"><Rich text={sample.title} /></h3>
            <span className="s-badge">{kit('sampleBadge')}</span>
          </div>
          <dl className="s-sample-rows">
            {sample.rows.map((r, i) => (
              <div key={r.label} className="s-sample-row" data-total={i === sample.rows.length - 1}>
                <dt>{r.label}</dt>
                <dd className="s-num" dir="ltr">{r.value}</dd>
              </div>
            ))}
          </dl>
        </Reveal>
      </div>
    </section>
  );
}

export function WorksWith({ locale, slugs }: { locale: Locale; slugs: string[] }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section" aria-labelledby="s-works">
      <div className="s-container">
        <SectionHead id="s-works" title={kit('worksWithTitle')} />
        <ul className="s-cards">
          {slugs.map((slug, i) => {
            const page = pageById(`modules-${slug}`);
            if (!page) return null;
            return (
              <Reveal as="li" key={slug} delay={i * 60}>
                <Link className="s-link-card" href={pathFor(locale, page.path)}>
                  <span className="s-link-card-icon"><Icon name={page.icon} /></span>
                  <span className="s-link-card-title">{pages(`${page.id}.title`)}</span>
                  <span className="s-link-card-desc">{pages(`${page.id}.description`)}</span>
                </Link>
              </Reveal>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

export function Controls({ locale, items }: { locale: Locale; items: string[] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-controls">
      <div className="s-container">
        <SectionHead id="s-controls" title={kit('controlsTitle')} />
        <ul className="s-controls">
          {items.map((c, i) => (
            <Reveal as="li" key={c} className="s-control" delay={i * 80}>
              <StatusMark state="solid" className="s-control-mark" />
              <p><Rich text={c} /></p>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Faq({ locale, items }: { locale: Locale; items: ModuleCopy['faq'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-faq">
      <div className="s-container s-narrow">
        <SectionHead id="s-faq" title={kit('faqTitle')} />
        <div className="s-faq">
          {items.map((f) => (
            <details key={f.q} className="s-faq-item">
              <summary><span><Rich text={f.q} /></span><Icon name="chevron" className="s-faq-chev" /></summary>
              <p><Rich text={f.a} /></p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}

export const faqLd = (items: ModuleCopy['faq']) => ({
  '@context': 'https://schema.org',
  '@type': 'FAQPage',
  mainEntity: items.map((f) => ({ '@type': 'Question', name: stripRich(f.q), acceptedAnswer: { '@type': 'Answer', text: stripRich(f.a) } })),
});

export function CtaBand({ locale }: { locale: Locale }) {
  const kit = getT(locale, 'pageKit');
  const nav = getT(locale, 'nav');
  return (
    <section className="s-cta-band">
      <div className="s-container s-cta-inner">
        <h2 className="s-h2">{kit('ctaTitle')}</h2>
        <p className="s-lede">{kit('ctaBody')}</p>
        <Link className="s-btn s-btn-primary" href={pathFor(locale, 'contact')}>{nav('bookDemo')}</Link>
        <p className="s-reviewed">{kit('lastReviewed')}</p>
      </div>
    </section>
  );
}
