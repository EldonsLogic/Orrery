import type { Locale } from '../../../i18n';
import { CONTACT_EMAIL } from '../../../site/config';
import { pageById, type SitePage } from '../../../site/pages';
import type { HelpCopy } from '../../../site/resources';
import { breadcrumbLd, pathFor } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { Icon } from '../Icon';
import { JsonLd } from '../JsonLd';
import { Rich } from '../page/Rich';
import { faqLd } from '../page/Sections';
import { HelpSearch, type HelpTopic } from './HelpSearch';
import { ResHero } from './parts';

export function HelpView({ locale, page, copy }: { locale: Locale; page: SitePage; copy: HelpCopy }) {
  const h = getT(locale, 'help');
  const pages = getT(locale, 'pages');
  const topics: HelpTopic[] = copy.topics.map((t) => ({
    ...t,
    articles: t.articles.map(({ link, ...a }) => {
      const target = link ? pageById(link) : undefined;
      return target ? { ...a, link: { href: pathFor(locale, target.path), label: pages(`${target.id}.title`) } } : a;
    }),
  }));
  const labels = {
    searchLabel: h('searchLabel'), searchPlaceholder: h('searchPlaceholder'), clear: h('clear'),
    results: h('results'), noResults: h('noResults'),
  };
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.topics.flatMap((t) => t.articles))} />
      <ResHero locale={locale} page={page} h1={copy.h1} answer={copy.answer} reviewed={copy.reviewed} />
      <section className="s-section s-help">
        <div className="s-container s-res-col">
          <HelpSearch topics={topics} labels={labels} />
        </div>
      </section>
      <section className="s-section s-section-band" aria-labelledby="help-contact">
        <div className="s-container s-res-col">
          <div className="s-help-contact">
            <span className="s-tile-icon"><Icon name="contact" /></span>
            <div>
              <h2 className="s-h3" id="help-contact">{copy.contact.title}</h2>
              <p><Rich text={copy.contact.body} /></p>
            </div>
            <a className="s-btn s-btn-primary" href={`mailto:${CONTACT_EMAIL}`}>
              {h('email')} <bdi dir="ltr">{CONTACT_EMAIL}</bdi>
            </a>
          </div>
        </div>
      </section>
    </main>
  );
}
