import type { Locale } from '../../../i18n';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { ModuleGroups } from './ModuleGroups';
import { CtaBand } from './Sections';

export function ModuleHub({ locale, page }: { locale: Locale; page: SitePage }) {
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
            <p className="s-lede">{pages(`${page.id}.description`)} {kit('hubLede')}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-section">
        <div className="s-container"><ModuleGroups locale={locale} /></div>
      </section>
      <CtaBand locale={locale} />
    </main>
  );
}
