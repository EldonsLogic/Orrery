import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { CountryCopy } from '../../../site/content';
import { pageById } from '../../../site/pages';
import { pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { Reveal } from '../Reveal';
import { Rich } from './Rich';
import { SectionHead } from './Sections';
import { StatusMark } from './StatusMark';

export function TaxStrip({ locale, taxes }: { locale: Locale; taxes: CountryCopy['taxes'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-taxes">
      <div className="s-container">
        <SectionHead id="s-taxes" title={kit('taxesTitle')} />
        <ul className="s-taxes">
          {taxes.map((t, i) => (
            <Reveal as="li" key={t.name} className="s-tax" delay={i * 70}>
              <span className="s-tax-name"><Rich text={t.name} /></span>
              {t.localName && <span className="s-tax-local"><bdi>{t.localName}</bdi></span>}
              <p><Rich text={t.what} /></p>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  );
}

/** Each deadline or duty: date (if there is one), authority, and a link to the official page with the date we checked it. */
export function Obligations({ locale, items }: { locale: Locale; items: CountryCopy['obligations'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-obl">
      <div className="s-container s-narrow-wide">
        <SectionHead id="s-obl" title={kit('obligationsTitle')} lede={kit('obligationsLede')} />
        <ol className="s-timeline">
          {items.map((o, i) => (
            <Reveal as="li" key={o.item} className="s-tl-item" delay={60}>
              <span className="s-tl-dot">{i + 1}</span>
              <div className="s-tl-body">
                {o.date && <span className="s-obl-date"><bdi>{o.date}</bdi></span>}
                <h3 className="s-h3"><Rich text={o.item} /></h3>
                <p className="s-obl-meta">
                  <span>{kit('authority')}: <Rich text={o.authority} /></span>
                  <a className="s-obl-src" href={o.sourceUrl} target="_blank" rel="noopener noreferrer">
                    {kit('source')}<Icon name="external" className="s-obl-ext" />
                    <span className="s-sr">{kit('newTab')}</span>
                  </a>
                  <span>{kit('verifiedOn')} <bdi dir="ltr">{o.verifiedOn}</bdi></span>
                </p>
              </div>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

export function Covers({ locale, items }: { locale: Locale; items: CountryCopy['covers'] }) {
  const kit = getT(locale, 'pageKit');
  const pages = getT(locale, 'pages');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-covers">
      <div className="s-container">
        <SectionHead id="s-covers" title={kit('coversTitle')} />
        <ul className="s-cards">
          {items.map((c, i) => {
            const page = pageById(`modules-${c.module}`);
            const body = (
              <>
                <span className="s-link-card-icon"><Icon name={page?.icon ?? 'check'} /></span>
                <span className="s-link-card-title">{page ? pages(`${page.id}.title`) : c.module}</span>
                <span className="s-link-card-desc"><Rich text={c.text} /></span>
              </>
            );
            return (
              <Reveal as="li" key={c.module} delay={i * 60}>
                {page ? <Link className="s-link-card" href={pathFor(locale, page.path)}>{body}</Link> : <div className="s-link-card">{body}</div>}
              </Reveal>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

export function YouDo({ locale, items }: { locale: Locale; items: string[] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-youdo">
      <div className="s-container">
        <SectionHead id="s-youdo" title={kit('youDoTitle')} lede={kit('youDoLede')} />
        <ul className="s-controls">
          {items.map((c, i) => (
            <Reveal as="li" key={c} className="s-control" delay={i * 70}>
              <StatusMark state="solid" className="s-control-mark" />
              <p><Rich text={c} /></p>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Setup({ locale, steps }: { locale: Locale; steps: CountryCopy['setup'] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section s-section-band" aria-labelledby="s-setup">
      <div className="s-container s-narrow-wide">
        <SectionHead id="s-setup" title={kit('setupTitle')} />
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

export function GoLive({ locale, items }: { locale: Locale; items: string[] }) {
  const kit = getT(locale, 'pageKit');
  return (
    <section className="s-section" aria-labelledby="s-golive">
      <div className="s-container s-narrow-wide">
        <SectionHead id="s-golive" title={kit('goLiveTitle')} />
        <ul className="s-checklist">
          {items.map((c, i) => (
            <Reveal as="li" key={c} className="s-check" delay={i * 60}>
              <span className="s-check-box" aria-hidden="true"><Icon name="check" /></span>
              <span><Rich text={c} /></span>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  );
}
