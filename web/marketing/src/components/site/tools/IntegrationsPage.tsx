import Link from 'next/link';
import type { Locale } from '../../../i18n';
import type { IconName } from '../../../site/icons';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { toolsCopy } from '../../../site/tools/copy';
import { Breadcrumbs } from '../Breadcrumbs';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Reveal } from '../Reveal';
import { CtaBand, Faq, faqLd, SectionHead } from '../page/Sections';

// The integrations directory. Families only: a provider is named once its adapter is in a contract or plan row
// (website-information-architecture.md). No provider has an adapter row yet, so none is named.
export function IntegrationsPage({ locale, page }: { locale: Locale; page: SitePage }) {
  const c = toolsCopy(locale);
  const copy = c.integrations;
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <section className="s-hero">
        <div className="s-container">
          <Breadcrumbs locale={locale} page={page} />
          <Reveal className="s-hero-body">
            <span className="s-hero-icon"><Icon name={page.icon} /></span>
            <h1 className="s-h1">{copy.h1}</h1>
            <p className="s-lede">{copy.answer}</p>
          </Reveal>
        </div>
      </section>
      <section className="s-section" aria-labelledby="i-dir">
        <div className="s-container t-stack">
          <p className="t-signoff t-statusnote"><Icon name="rules" className="t-signoff-icon" /><span>{copy.statusNote}</span></p>
          <SectionHead id="i-dir" title={copy.directoryTitle} />
          <nav aria-label={copy.jump}>
            <ul className="i-jump">
              {copy.families.map((f) => <li key={f.id}><a href={`#fam-${f.id}`}>{f.title}</a></li>)}
            </ul>
          </nav>
          <ul className="i-grid">
            {copy.families.map((f) => (
              <li key={f.id} id={`fam-${f.id}`} className="i-card">
                <div className="i-head">
                  <span className="s-link-card-icon"><Icon name={f.icon as IconName} /></span>
                  <h3 className="s-h3">{f.title}</h3>
                  <span className="i-status" data-status={f.status}><span className="t-sr">{copy.statusLabel}: </span>{copy.statuses[f.status]}</span>
                </div>
                <dl className="i-dl">
                  <div><dt>{copy.connectsLabel}</dt><dd>{f.connects}</dd></div>
                  <div><dt>{copy.controlLabel}</dt><dd>{f.control}</dd></div>
                </dl>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="i-req">
        <div className="s-container s-narrow t-stack">
          <SectionHead id="i-req" title={copy.requestTitle} lede={copy.requestBody} />
          <div><Link className="s-btn s-btn-secondary" href={pathFor(locale, 'contact')}>{copy.requestCta}</Link></div>
        </div>
      </section>
      <Faq locale={locale} items={copy.faq} />
      <CtaBand locale={locale} />
    </main>
  );
}
