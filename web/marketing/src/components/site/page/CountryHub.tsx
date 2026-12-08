import Link from 'next/link';
import type { Locale } from '../../../i18n';
import { COUNTRY_CODES, COUNTRY_SLUG } from '../../../site/content';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { CtaBand } from './Sections';

/** /countries/: the four phase-1 markets as cards. */
export function CountryHub({ locale, page }: { locale: Locale; page: SitePage }) {
  const pages = getT(locale, 'pages');
  const kit = getT(locale, 'pageKit');
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <section className="s-hero">
        <div className="s-container">
          <Breadcrumbs locale={locale} page={page} />
          <Reveal className="s-hero-body">
            <span className="s-hero-icon"><Icon name={page.icon} /></span>
            <h1 className="s-h1">{pages(`${page.id}.title`)}</h1>
            <p className="s-lede">{pages(`${page.id}.description`)} {kit('countriesHubLede')}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-section">
        <div className="s-container">
          <ul className="s-cards s-cards-wide">
            {COUNTRY_CODES.map((code, i) => {
              const id = `countries-${COUNTRY_SLUG[code]}`;
              return (
                <Reveal as="li" key={code} delay={i * 70}>
                  <Link className="s-link-card" href={pathFor(locale, `countries/${COUNTRY_SLUG[code]}`)}>
                    <span className="s-link-card-icon"><span className="s-code">{code}</span></span>
                    <span className="s-link-card-title">{pages(`${id}.title`)}</span>
                    <span className="s-link-card-desc">{pages(`${id}.description`)}</span>
                    <span className="s-bp-open">{kit('viewCountry')}<Icon name="arrow" className="s-bp-arrow" /></span>
                  </Link>
                </Reveal>
              );
            })}
          </ul>
        </div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
