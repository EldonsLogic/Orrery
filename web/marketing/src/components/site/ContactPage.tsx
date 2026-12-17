import type { Locale } from '../../i18n';
import { CONTACT_EMAIL } from '../../site/config';
import type { SitePage } from '../../site/pages';
import { breadcrumbLd } from '../../site/seo';
import { getT } from '../../site/translator';
import { Breadcrumbs } from './Breadcrumbs';
import { Icon } from './Icon';
import { JsonLd } from './JsonLd';
import { Reveal } from './Reveal';

// Contact and demo: what a demo shows, and one working mailto to the public address (WEB-042).
export function ContactPage({ locale, page }: { locale: Locale; page: SitePage }) {
  const t = getT(locale, 'pages');
  const c = getT(locale, 'contactPage');
  const sees = [0, 1, 2].map((i) => c(`sees.${i}`));
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <section className="s-hero">
        <div className="s-container">
          <Breadcrumbs locale={locale} page={page} />
          <Reveal className="s-hero-body">
            <span className="s-hero-icon"><Icon name={page.icon} /></span>
            <h1 className="s-h1">{t(`${page.id}.title`)}</h1>
            <p className="s-lede">{t(`${page.id}.description`)}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-band" aria-labelledby="demo-sees">
        <div className="s-container">
          <Reveal className="s-note" delay={80}>
            <h2 className="s-h3" id="demo-sees">{c('seeTitle')}</h2>
            <ul className="s-res-list">{sees.map((s) => <li key={s}>{s}</li>)}</ul>
            <p className="s-note-sub">{c('sample')}</p>
            <p>{c('next')}</p>
            <div className="s-cta-row">
              <a className="s-btn s-btn-primary" href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(c('subject'))}`}>
                {c('cta')} <bdi dir="ltr">{CONTACT_EMAIL}</bdi>
              </a>
            </div>
          </Reveal>
        </div>
      </section>
    </main>
  );
}
