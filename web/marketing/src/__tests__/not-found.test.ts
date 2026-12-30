// QA-014: an address that does not exist answers in the visitor's language, with the site's header and main area.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createElement } from 'react';
import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Page, { generateMetadata } from '../app/[locale]/404/page';
import { ROUTED_PAGES } from '../site/pages';

const root = join(__dirname, '..', '..');
const vercel = JSON.parse(readFileSync(join(root, 'vercel.json'), 'utf8'));

describe('page not found (QA-014)', () => {
  it.each([
    ['en', 'Page not found', '/en/'],
    ['ar', 'الصفحة غير موجودة', '/ar/'],
  ])('%s: a heading in that language, a way home, and it says what it is', async (locale, heading, home) => {
    const params = Promise.resolve({ locale });
    const out = renderToString(createElement('div', null, await Page({ params })));
    expect(out).toContain('<main id="main"');
    expect(out).toContain('data-page-state="not-found"');
    expect(out).toMatch(new RegExp(`<h1[^>]*>${heading}</h1>`));
    expect(out).toContain(`href="${home}"`);
    expect((await generateMetadata({ params })).robots).toEqual({ index: false });
  });

  it('is not one of the pages the sitemaps and menus list', () => {
    expect(ROUTED_PAGES.map((p) => p.path)).not.toContain('404');
  });

  it('vercel.json has no routes beside headers: the host would send the pages without the security policy', () => {
    expect(vercel.headers[0].headers[0].key).toBe('Content-Security-Policy');
    expect(vercel).not.toHaveProperty('routes');
  });

  it('the English page, which the host serves for every unknown address, leads to the Arabic one', async () => {
    const en = renderToString(createElement('div', null, await Page({ params: Promise.resolve({ locale: 'en' }) })));
    expect(en).toMatch(/<p lang="ar" dir="rtl"><a href="\/ar\/404\/">/);
    const ar = renderToString(createElement('div', null, await Page({ params: Promise.resolve({ locale: 'ar' }) })));
    expect(ar).not.toContain('href="/ar/404/"');
  });

  it('the build puts the English one at 404.html before the export is checked', () => {
    const { build } = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8')).scripts;
    expect(build).toMatch(/next build && node scripts\/copy-404\.mjs && node \.\.\/scripts\/externalize/);
  });
});
