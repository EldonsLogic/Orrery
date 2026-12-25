import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { ContactPage } from '../../../components/site/ContactPage';
import { PagePlaceholder } from '../../../components/site/PagePlaceholder';
import { CountryHub } from '../../../components/site/page/CountryHub';
import { CountryPage } from '../../../components/site/page/CountryPage';
import { ModuleHub } from '../../../components/site/page/ModuleHub';
import { ModulePage } from '../../../components/site/page/ModulePage';
import { IntegrationsPage } from '../../../components/site/tools/IntegrationsPage';
import { ToolPage, ToolsHub } from '../../../components/site/tools/ToolPage';
import { ProductPage } from '../../../components/site/page/ProductPage';
import { SolutionPage } from '../../../components/site/page/SolutionPage';
import { DocView, LegalHub } from '../../../components/site/resource/DocView';
import { CompareView } from '../../../components/site/resource/CompareView';
import { FactsView } from '../../../components/site/resource/FactsView';
import { TermView } from '../../../components/site/resource/GlossaryView';
import { GuideView } from '../../../components/site/resource/GuideView';
import { HelpView } from '../../../components/site/resource/HelpView';
import { CompareHub, GlossaryHub, GuidesHub } from '../../../components/site/resource/Hubs';
import { TrustView } from '../../../components/site/resource/TrustView';
import { companyCopy, legalCopy } from '../../../site/docs';
import { isLocale, locales, type Locale } from '../../../i18n';
import { getCopy, type CountryCopy, type ModuleCopy, type ProductCopy, type SolutionCopy } from '../../../site/content';
import { compareCopy, factsCopy, guideCopy, helpCopy, termCopy, trustCopy } from '../../../site/resources';
import { pageByPath, ROUTED_PAGES } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
import { TOOL_PATHS, toolsCopy } from '../../../site/tools/copy';
import { buildMetadata } from '../../../site/seo';
import { getT } from '../../../site/translator';

export const dynamicParams = false;

export function generateStaticParams() {
  return locales.flatMap((locale) => ROUTED_PAGES.map((p) => ({ locale, slug: p.path.split('/') })));
}

async function resolve(params: Promise<{ locale: string; slug: string[] }>) {
  const { locale, slug } = await params;
  const page = isLocale(locale) ? pageByPath(slug.join('/')) : undefined;
  if (!page || !isLocale(locale)) notFound();
  return { locale, page };
}

type AnyCopy = ModuleCopy | ProductCopy | SolutionCopy | CountryCopy;
const copyFor = (locale: Locale, path: string) => getCopy<AnyCopy>(path, locale);
const docFor = (locale: Locale, path: string) => {
  const [kind, slug] = path.split('/');
  return kind === 'legal' ? (slug ? legalCopy(slug, locale) : undefined) : slug ? undefined : companyCopy(kind, locale);
};

/** Title and description of the resource pages (compare, guides, glossary terms, facts, trust, company and legal), from content/resources. */
function resourceMeta(locale: Locale, path: string): { title: string; description: string } | undefined {
  const [kind, slug] = path.split('/');
  const c = kind === 'compare' && slug ? compareCopy(slug, locale) : kind === 'guides' && slug ? guideCopy(slug, locale)
    : path === 'facts' ? factsCopy(locale) : path === 'trust' ? trustCopy(locale) : path === 'help' ? helpCopy(locale) : docFor(locale, path);
  if (c) return { title: stripRich(c.metaTitle), description: stripRich(c.metaDescription) };
  const term = kind === 'glossary' && slug ? termCopy(slug, locale) : undefined;
  return term ? { title: `${term.term} | ${getT(locale, 'pages')('glossary.title')}`, description: stripRich(term.definition) } : undefined;
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string; slug: string[] }> }): Promise<Metadata> {
  const { locale, page } = await resolve(params);
  const res = resourceMeta(locale, page.path);
  if (res) return buildMetadata(locale, page.path, res.title, res.description);
  const copy = copyFor(locale, page.path);
  if (copy) return buildMetadata(locale, page.path, stripRich(copy.metaTitle), stripRich(copy.metaDescription));
  if (page.path in TOOL_PATHS) { const tc = toolsCopy(locale)[TOOL_PATHS[page.path]]; return buildMetadata(locale, page.path, tc.metaTitle, tc.metaDescription); }
  if (page.path === 'integrations') { const ic = toolsCopy(locale).integrations; return buildMetadata(locale, page.path, ic.metaTitle, ic.metaDescription); }
  const t = getT(locale, 'pages');
  return buildMetadata(locale, page.path, t(`${page.id}.title`), t(`${page.id}.description`));
}

export default async function Page({ params }: { params: Promise<{ locale: string; slug: string[] }> }) {
  const { locale, page } = await resolve(params);
  const [kind, slug] = page.path.split('/');
  if (kind === 'compare' && slug) { const c = compareCopy(slug, locale); if (c) return <CompareView locale={locale} page={page} copy={c} />; }
  if (kind === 'guides' && slug) { const c = guideCopy(slug, locale); if (c) return <GuideView locale={locale} page={page} copy={c} />; }
  if (kind === 'glossary' && slug) { const c = termCopy(slug, locale); if (c) return <TermView locale={locale} page={page} copy={c} />; }
  if (page.path === 'facts') { const c = factsCopy(locale); if (c) return <FactsView locale={locale} page={page} copy={c} />; }
  if (page.path === 'trust') { const c = trustCopy(locale); if (c) return <TrustView locale={locale} page={page} copy={c} />; }
  if (page.path === 'help') { const c = helpCopy(locale); if (c) return <HelpView locale={locale} page={page} copy={c} />; }
  const doc = docFor(locale, page.path);
  if (doc) return <DocView locale={locale} page={page} copy={doc} />;
  if (page.path === 'legal') return <LegalHub locale={locale} page={page} />;
  if (page.path === 'compare') return <CompareHub locale={locale} page={page} />;
  if (page.path === 'guides') return <GuidesHub locale={locale} page={page} />;
  if (page.path === 'glossary') return <GlossaryHub locale={locale} page={page} />;
  const copy = copyFor(locale, page.path);
  if (copy && page.group === 'module') return <ModulePage locale={locale} page={page} copy={copy as ModuleCopy} />;
  if (copy && page.group === 'solution') return <SolutionPage locale={locale} page={page} copy={copy as SolutionCopy} />;
  if (copy && page.group === 'country') return <CountryPage locale={locale} page={page} copy={copy as CountryCopy} />;
  if (copy) return <ProductPage locale={locale} page={page} copy={copy as ProductCopy} />;
  if (page.path === 'modules') return <ModuleHub locale={locale} page={page} />;
  if (page.path === 'countries') return <CountryHub locale={locale} page={page} />;
  if (page.path in TOOL_PATHS) return <ToolPage locale={locale} page={page} />;
  if (page.path === 'tools') return <ToolsHub locale={locale} page={page} />;
  if (page.path === 'integrations') return <IntegrationsPage locale={locale} page={page} />;
  if (page.path === 'contact') return <ContactPage locale={locale} page={page} />;
  return <PagePlaceholder locale={locale} page={page} />;
}
