// URLs, metadata, structured data and sitemap XML, all derived from pages.ts. Pure functions, no server code.
import type { Metadata } from 'next';
import { locales, type Locale } from '../i18n';
import { CONTACT_EMAIL, SAME_AS, SITE_NAME, SITE_PUBLIC, SITE_URL } from './config';
import { pageById, ROUTED_PAGES, type SitePage } from './pages';
import { getT } from './translator';

/** Path with locale and trailing slash (the static export sets trailing slashes). '' is the home page. */
export const pathFor = (locale: Locale, slug = '') => `/${locale}/${slug ? `${slug}/` : ''}`;
export const absolute = (path: string) => `${SITE_URL}${path}`;

/** hreflang pairs for en and ar; x-default is the English version of the same page. */
export function alternatesFor(locale: Locale, slug = '') {
  return {
    canonical: absolute(pathFor(locale, slug)),
    languages: {
      en: absolute(pathFor('en', slug)),
      ar: absolute(pathFor('ar', slug)),
      'x-default': absolute(pathFor('en', slug)),
    },
  };
}

export function buildMetadata(locale: Locale, slug: string, title: string, description: string): Metadata {
  const url = absolute(pathFor(locale, slug));
  return {
    metadataBase: new URL(SITE_URL),
    title,
    description,
    alternates: alternatesFor(locale, slug),
    openGraph: { type: 'website', siteName: SITE_NAME, title, description, url, locale: locale === 'ar' ? 'ar_AR' : 'en_US' },
  };
}

/** Breadcrumb trail for a page: home, its parent (if any), then the page. */
export function trailFor(page: SitePage): SitePage[] {
  const parent = page.parent ? pageById(page.parent) : undefined;
  return parent ? [parent, page] : [page];
}

export const jsonLd = (data: unknown) => JSON.stringify(data).replaceAll('<', '\\u003c');

export function organizationLd() {
  return {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    name: SITE_NAME,
    url: SITE_URL,
    email: CONTACT_EMAIL,
    logo: absolute('/icons/icon-512.png'),
    sameAs: [...SAME_AS],
  };
}

export function breadcrumbLd(locale: Locale, page: SitePage) {
  const home = getT(locale, 'common')('home');
  const t = getT(locale, 'pages');
  const items = [
    { name: home, url: absolute(pathFor(locale)) },
    ...trailFor(page).map((p) => ({ name: t(`${p.id}.title`), url: absolute(pathFor(locale, p.path)) })),
  ];
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: items.map((it, i) => ({ '@type': 'ListItem', position: i + 1, name: it.name, item: it.url })),
  };
}

const esc = (s: string) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const xmlHead = '<?xml version="1.0" encoding="UTF-8"?>\n';

/** One sitemap per language, each URL carrying its hreflang alternates. */
export function sitemapXml(locale: Locale): string {
  const slugs = ['', ...ROUTED_PAGES.map((p) => p.path)];
  const rows = slugs.map((slug) => {
    const alts = alternatesFor(locale, slug).languages;
    const links = Object.entries(alts)
      .map(([hl, href]) => `<xhtml:link rel="alternate" hreflang="${hl}" href="${esc(href)}"/>`)
      .join('');
    return `<url><loc>${esc(absolute(pathFor(locale, slug)))}</loc>${links}</url>`;
  });
  return `${xmlHead}<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">${rows.join('')}</urlset>\n`;
}

export function sitemapIndexXml(): string {
  const rows = locales.map((l) => `<sitemap><loc>${absolute(`/sitemap-${l}.xml`)}</loc></sitemap>`);
  return `${xmlHead}<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${rows.join('')}</sitemapindex>\n`;
}

export function robotsTxt(): string {
  if (!SITE_PUBLIC) return 'User-agent: *\nDisallow: /\n';
  return `User-agent: *\nAllow: /\n\nSitemap: ${absolute('/sitemap.xml')}\n`;
}
