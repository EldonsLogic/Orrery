import type { Locale } from '../../../i18n';
import type { SolutionCopy } from '../../../site/content';
import type { SitePage } from '../../../site/pages';
import { pageById } from '../../../site/pages';
import { breadcrumbLd } from '../../../site/seo';
import { getT } from '../../../site/translator';
import { JsonLd } from '../JsonLd';
import { PageHero } from './Hero';
import { AlsoUses } from './ExtraSections';
import { MarkArt } from './ProductPage';
import { CtaBand, Faq, SampleCard, faqLd } from './Sections';
import { BlueprintCards, MonthInLife, RulesAndChecklist, SolutionNav } from './SolutionSections';

/** Solution template: industries, roles and the accountants page. */
export function SolutionPage({ locale, page, copy }: { locale: Locale; page: SitePage; copy: SolutionCopy }) {
  const pages = getT(locale, 'pages');
  const labels = copy.blueprint.modules.flatMap((m) => {
    const p = pageById(`modules-${m.slug}`);
    return p ? [pages(`${p.id}.title`)] : [];
  });
  return (
    <main id="main" className="s-main">
      <JsonLd data={breadcrumbLd(locale, page)} />
      <JsonLd data={faqLd(copy.faq)} />
      <PageHero locale={locale} page={page} eyebrow={copy.eyebrow} h1={copy.h1} answer={copy.answer} secondary="how-it-works">
        <MarkArt labels={labels} />
      </PageHero>
      <BlueprintCards locale={locale} blueprint={copy.blueprint} />
      <AlsoUses locale={locale} slugs={copy.alsoUses} />
      <MonthInLife locale={locale} steps={copy.monthInLife} />
      <RulesAndChecklist locale={locale} rules={copy.sectorRules} checklist={copy.beforeGoLive} />
      <SampleCard locale={locale} sample={copy.example} />
      <Faq locale={locale} items={copy.faq} />
      <SolutionNav locale={locale} page={page} />
      <CtaBand locale={locale} />
    </main>
  );
}
