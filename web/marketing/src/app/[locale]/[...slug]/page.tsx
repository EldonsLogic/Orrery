import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { PagePlaceholder } from '../../../components/site/PagePlaceholder';
import { ModuleHub } from '../../../components/site/page/ModuleHub';
import { ModulePage } from '../../../components/site/page/ModulePage';
import { ProductPage } from '../../../components/site/page/ProductPage';
import { isLocale, locales, type Locale } from '../../../i18n';
import { getCopy, PRODUCT_SLUGS, type ModuleCopy, type ProductCopy } from '../../../site/content';
import { pageByPath, ROUTED_PAGES } from '../../../site/pages';
import { stripRich } from '../../../site/rich';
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

const slugOf = (path: string) => path.split('/').pop() ?? path;
const isProduct = (path: string) => (PRODUCT_SLUGS as readonly string[]).includes(path);
function copyFor(locale: Locale, path: string) {
  return path.startsWith('modules/') || isProduct(path) ? getCopy<ModuleCopy | ProductCopy>(slugOf(path), locale) : undefined;
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string; slug: string[] }> }): Promise<Metadata> {
  const { locale, page } = await resolve(params);
  const copy = copyFor(locale, page.path);
  if (copy) return buildMetadata(locale, page.path, stripRich(copy.metaTitle), stripRich(copy.metaDescription));
  const t = getT(locale, 'pages');
  return buildMetadata(locale, page.path, t(`${page.id}.title`), t(`${page.id}.description`));
}

export default async function Page({ params }: { params: Promise<{ locale: string; slug: string[] }> }) {
  const { locale, page } = await resolve(params);
  const copy = copyFor(locale, page.path);
  if (copy && page.group === 'module') return <ModulePage locale={locale} page={page} copy={copy as ModuleCopy} />;
  if (copy) return <ProductPage locale={locale} page={page} copy={copy as ProductCopy} />;
  if (page.path === 'modules') return <ModuleHub locale={locale} page={page} />;
  return <PagePlaceholder locale={locale} page={page} />;
}
