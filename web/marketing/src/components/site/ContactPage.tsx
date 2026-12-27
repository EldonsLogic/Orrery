import type { Locale } from '../../i18n';
import { CONTACT_EMAIL } from '../../site/config';
import { pageByPath, type SitePage } from '../../site/pages';
import { breadcrumbLd, pathFor } from '../../site/seo';
import { getT } from '../../site/translator';
import { Breadcrumbs } from './Breadcrumbs';
import { DemoForm, type DemoFormText } from './DemoForm';
import { Icon } from './Icon';
import { JsonLd } from './JsonLd';
import { Reveal } from './Reveal';

/**
 * Book a demo (WEB-042): what a demo shows, what happens next, and the request form. The form is complete; its final
 * submission is a pre-launch item (see site/demo-request.ts).
 */
export function ContactPage({ locale, page }: { locale: Locale; page: SitePage }) {
  const t = getT(locale, 'pages');
  const c = getT(locale, 'contactPage');
  const f = (key: string) => c(`form.${key}`);
  const sees = [0, 1, 2, 3].map((i) => c(`sees.${i}`));
  const keys = <K extends string>(prefix: string, list: readonly K[]) => Object.fromEntries(list.map((k) => [k, f(`${prefix}.${k}`)]));
  const text: DemoFormText = {
    title: f('title'), name: f('name'), email: f('email'), company: f('company'), size: f('size'), country: f('country'), message: f('message'),
    optional: f('optional'), language: f('language'), choose: f('choose'), consent: f('consent'), privacy: f('privacy'), submit: f('submit'),
    errorsTitle: f('errorsTitle'), subject: f('subject'), successTitle: f('successTitle'), successBody: f('successBody'), fallback: f('fallback'),
    sizes: keys('sizes', ['1-10', '11-50', '51-100', '100+']), countries: keys('countries', ['sa', 'ae', 'eg', 'qa', 'other']),
    languages: keys('languages', ['ar', 'en']), errors: { required: f('errors.required'), email: f('errors.email'), tooLong: f('errors.tooLong'), fieldTooLong: f('errors.fieldTooLong') }, count: f('count'),
  };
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
        <div className="s-container s-demo-layout">
          <Reveal className="s-demo-info" delay={80}>
            <h2 className="s-h3" id="demo-sees">{c('seeTitle')}</h2>
            <ul className="s-res-list">{sees.map((s) => <li key={s}>{s}</li>)}</ul>
            <p className="s-note-sub">{c('sample')}</p>
            <h2 className="s-h3">{c('nextTitle')}</h2>
            <p>{c('next')}</p>
          </Reveal>
          <Reveal delay={120}>
            <DemoForm text={text} email={CONTACT_EMAIL} privacyHref={pageByPath('legal/privacy') && pathFor(locale, 'legal/privacy')} locale={locale} />
          </Reveal>
        </div>
      </section>
    </main>
  );
}
