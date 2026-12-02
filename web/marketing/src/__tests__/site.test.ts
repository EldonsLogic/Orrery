import { describe, expect, it } from 'vitest';
import { buildFooter, FOOTER_COLUMNS } from '../site/footer';
import { buildMenu } from '../site/menu';
import { PAGES, ROUTED_PAGES, pageById } from '../site/pages';
import { alternatesFor, breadcrumbLd, organizationLd, pathFor, robotsTxt, sitemapIndexXml, sitemapXml } from '../site/seo';

describe('page map', () => {
  it('has unique ids and paths, and ids derive from paths', () => {
    expect(new Set(PAGES.map((p) => p.id)).size).toBe(PAGES.length);
    expect(new Set(PAGES.map((p) => p.path)).size).toBe(PAGES.length);
    for (const p of PAGES) expect(p.id).toBe(p.path.replaceAll('/', '-'));
  });

  it('has the 19 modules, 4 countries and a resolvable parent for every child', () => {
    expect(PAGES.filter((p) => p.group === 'module')).toHaveLength(19);
    expect(PAGES.filter((p) => p.group === 'country')).toHaveLength(4);
    for (const p of PAGES) if (p.parent) expect(pageById(p.parent), p.id).toBeDefined();
  });
});

describe('menu and footer', () => {
  it('builds four panels, each with real links and a feature card', () => {
    for (const locale of ['en', 'ar'] as const) {
      const menu = buildMenu(locale);
      expect(menu.map((p) => p.id)).toEqual(['product', 'solutions', 'countries', 'resources']);
      for (const panel of menu) {
        expect(panel.columns.length).toBeGreaterThan(0);
        expect(panel.card.href).toMatch(new RegExp(`^/${locale}/`));
        for (const c of panel.columns) for (const l of c.links) expect(l.href).toMatch(new RegExp(`^/${locale}/.+/$`));
      }
    }
  });

  it('puts all 19 modules in the product panel and the footer', () => {
    const product = buildMenu('en')[0];
    expect(product.columns.flatMap((c) => c.links).filter((l) => l.href.includes('/modules/'))).toHaveLength(19);
    const footer = buildFooter('en');
    expect(footer.map((c) => c.id)).toEqual(FOOTER_COLUMNS);
    expect(footer.find((c) => c.id === 'modules')?.links).toHaveLength(19);
  });
});

describe('seo plumbing', () => {
  it('sets en, ar and x-default alternates with trailing slashes', () => {
    const a = alternatesFor('ar', 'modules/tax');
    expect(a.canonical).toBe('https://seshna.com/ar/modules/tax/');
    expect(a.languages).toEqual({
      en: 'https://seshna.com/en/modules/tax/',
      ar: 'https://seshna.com/ar/modules/tax/',
      'x-default': 'https://seshna.com/en/modules/tax/',
    });
    expect(pathFor('en')).toBe('/en/');
  });

  it('lists every routed page in each language sitemap, and indexes both', () => {
    for (const l of ['en', 'ar'] as const) {
      const xml = sitemapXml(l);
      expect(xml.match(/<url>/g)).toHaveLength(ROUTED_PAGES.length + 1);
      expect(xml).toContain(`https://seshna.com/${l}/`);
    }
    const index = sitemapIndexXml();
    expect(index).toContain('/sitemap-en.xml');
    expect(index).toContain('/sitemap-ar.xml');
  });

  it('disallows everything while the site is private', () => {
    expect(robotsTxt()).toBe('User-agent: *\nDisallow: /\n');
  });

  it('emits Organization and BreadcrumbList data', () => {
    expect(organizationLd()).toMatchObject({ '@type': 'Organization', name: 'Seshna', url: 'https://seshna.com', email: 'hello@seshna.com', sameAs: [] });
    const crumbs = breadcrumbLd('en', pageById('modules-tax')!);
    expect(crumbs.itemListElement.map((i) => i.name)).toEqual(['Home', 'Modules', 'Tax']);
  });
});
