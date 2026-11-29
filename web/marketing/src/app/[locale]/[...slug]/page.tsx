import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { PagePlaceholder } from '../../../components/site/PagePlaceholder';
import { isLocale, locales } from '../../../i18n';
import { pageByPath, ROUTED_PAGES } from '../../../site/pages';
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

export async function generateMetadata({ params }: { params: Promise<{ locale: string; slug: string[] }> }): Promise<Metadata> {
  const { locale, page } = await resolve(params);
  const t = getT(locale, 'pages');
  return buildMetadata(locale, page.path, t(`${page.id}.title`), t(`${page.id}.description`));
}

export default async function Page({ params }: { params: Promise<{ locale: string; slug: string[] }> }) {
  const { locale, page } = await resolve(params);
  return <PagePlaceholder locale={locale} page={page} />;
}
