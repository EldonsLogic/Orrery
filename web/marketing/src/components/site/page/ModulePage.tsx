import type { Locale } from '../../../i18n';
import type { ModuleCopy } from '../../../site/content';
import type { SitePage } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
import { absolute, breadcrumbLd, pathFor } from '../../../site/seo';
import { SITE_NAME } from '../../../site/config';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { PageHero } from './Hero';
import { SeshDemo } from './SeshDemo';
import { Connects, Features } from './ExtraSections';
import { Controls, CountryTable, CtaBand, Faq, SampleCard, ThreeColumns, WorksWith, faqLd } from './Sections';

const softwareLd = (locale: Locale, page: SitePage, c: ModuleCopy) => ({
  '@context': 'https://schema.org',
  '@type': 'SoftwareApplication',
  name: SITE_NAME,
  applicationCategory: 'BusinessApplication',
  operatingSystem: 'Web',
  description: stripRich(c.answer),
  url: absolute(pathFor(locale, page.path)),
  inLanguage: locale,
});

export function ModulePage({ locale, page, copy }: { locale: Locale; page: SitePage; copy: ModuleCopy }) {
  const kit = getT(locale, 'pageKit');
  const d = copy.seshDemo;
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={softwareLd(locale, page, copy)} />
      <JsonLd data={faqLd(copy.faq)} />
      <PageHero locale={locale} page={page} eyebrow={copy.eyebrow} h1={copy.h1} answer={copy.answer} secondary="how-it-works">
        <SeshDemo
          labels={{
            title: kit('seshInAction'), label: kit('demoLabel'), you: kit('you'), sesh: kit('sesh'),
            draft: kit('draft'), awaiting: kit('awaiting'), approved: kit('approved'),
          }}
          request={d.request} reply={d.reply} draft={d.draft} approves={d.approves}
        />
      </PageHero>
      <Features locale={locale} items={copy.features} />
      <ThreeColumns locale={locale} steps={copy.threeSteps} />
      <Connects locale={locale} data={copy.connects} />
      <CountryTable locale={locale} countries={copy.countries} />
      <SampleCard locale={locale} sample={copy.sampleOutput} />
      <WorksWith locale={locale} slugs={copy.worksWith} />
      <Controls locale={locale} items={copy.controls} />
      <Faq locale={locale} items={copy.faq} />
      <CtaBand locale={locale} />
    </main>
  );
}
