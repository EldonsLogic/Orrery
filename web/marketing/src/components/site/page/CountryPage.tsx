import type { Locale } from '../../../i18n';
import type { CountryCopy } from '../../../site/content';
import type { SitePage } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { stripRich } from '../../../site/rich';
import { JsonLd } from '../JsonLd';
import { Covers, GoLive, Obligations, Setup, TaxStrip, YouDo } from './CountrySections';
import { IconGrid } from './ExtraSections';
import { PageHero } from './Hero';
import { MarkArt } from './ProductPage';
import { CtaBand, Faq, faqLd } from './Sections';

/** Country template: /countries/<market>/. Dates and sources come from the copy file; nothing is computed here. */
export function CountryPage({ locale, page, copy }: { locale: Locale; page: SitePage; copy: CountryCopy }) {
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <PageHero locale={locale} page={page} eyebrow={copy.eyebrow} h1={copy.h1} answer={copy.answer} secondary="how-it-works">
        <MarkArt labels={copy.taxes.map((t) => stripRich(t.name))} />
      </PageHero>
      <TaxStrip locale={locale} taxes={copy.taxes} />
      <Obligations locale={locale} items={copy.obligations} />
      <Covers locale={locale} items={copy.covers} />
      <IconGrid id="s-run-here" title={copy.runHere.title} items={copy.runHere.items} band />
      <YouDo locale={locale} items={copy.youDo} />
      <Setup locale={locale} steps={copy.setup} />
      <GoLive locale={locale} items={copy.goLive} />
      <Faq locale={locale} items={copy.faq} />
      <CtaBand locale={locale} />
    </main>
  );
}
