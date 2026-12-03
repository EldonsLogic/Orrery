import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { PagePlaceholder } from '../../../components/site/PagePlaceholder';
import { CountryHub } from '../../../components/site/page/CountryHub';
import { CountryPage } from '../../../components/site/page/CountryPage';
import { ModuleHub } from '../../../components/site/page/ModuleHub';
import { ModulePage } from '../../../components/site/page/ModulePage';
import { IntegrationsPage } from '../../../components/site/tools/IntegrationsPage';
import { ToolPage, ToolsHub } from '../../../components/site/tools/ToolPage';
import { ProductPage } from '../../../components/site/page/ProductPage';
import { SolutionPage } from '../../../components/site/page/SolutionPage';
import { isLocale, locales, type Locale } from '../../../i18n';
import { getCopy, type CountryCopy, type ModuleCopy, type ProductCopy, type SolutionCopy } from '../../../site/content';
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

export async function generateMetadata({ params }: { params: Promise<{ locale: string; slug: string[] }> }): Promise<Metadata> {
  const { locale, page } = await resolve(params);
  const copy = copyFor(locale, page.path);
  if (copy) return buildMetadata(locale, page.path, stripRich(copy.metaTitle), stripRich(copy.metaDescription));
  if (page.path in TOOL_PATHS) { const tc = toolsCopy(locale)[TOOL_PATHS[page.path]]; return buildMetadata(locale, page.path, tc.metaTitle, tc.metaDescription); }
  if (page.path === 'integrations') { const ic = toolsCopy(locale).integrations; return buildMetadata(locale, page.path, ic.metaTitle, ic.metaDescription); }
  const t = getT(locale, 'pages');
  return buildMetadata(locale, page.path, t(`${page.id}.title`), t(`${page.id}.description`));
}

export default async function Page({ params }: { params: Promise<{ locale: string; slug: string[] }> }) {
  const { locale, page } = await resolve(params);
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
  return <PagePlaceholder locale={locale} page={page} />;
}
