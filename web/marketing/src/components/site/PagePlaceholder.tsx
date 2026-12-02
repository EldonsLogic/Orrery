import type { Locale } from '../../i18n';
import type { SitePage } from '../../site/pages';
import { breadcrumbLd } from '../../site/seo';
import { getT } from '../../site/translator';
import { Breadcrumbs } from './Breadcrumbs';
import { Icon } from './Icon';
import { JsonLd } from './JsonLd';
import { Reveal } from './Reveal';

// Stand-in for every page in the map until its template lands (WEB-040 onwards): shell, H1 from messages, a neutral note.
export function PagePlaceholder({ locale, page }: { locale: Locale; page: SitePage }) {
  const t = getT(locale, 'pages');
  const common = getT(locale, 'common');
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
      <section className="s-band">
        <div className="s-container">
          <Reveal className="s-note" delay={80}>
            <p>{common('placeholder')}</p>
            <p className="s-note-sub">{common('demoNote')}</p>
          </Reveal>
        </div>
      </section>
    </main>
  );
}
