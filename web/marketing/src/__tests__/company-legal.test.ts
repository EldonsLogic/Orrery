import { existsSync } from 'node:fs';
import path from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import legalState from '../../content/legal-state.json';
import { DocView } from '../components/site/resource/DocView';
import { ContactPage } from '../components/site/ContactPage';
import { COMPANY_SLUGS, companyCopy, legalCopy, type DocCopy } from '../site/docs';
import { CHECKED, DRAFT, isLive, LEGAL_SLUGS } from '../site/legal-state';
import { pageById, ROUTED_PAGES } from '../site/pages';
import { readResource } from '../site/resources';
import { sitemapXml } from '../site/seo';

const LOCALES = ['en', 'ar'] as const;
const REPO = path.resolve(process.cwd().endsWith('marketing') ? process.cwd() : path.join(process.cwd(), 'marketing'), '../..');
const FILES = [...COMPANY_SLUGS.map((s) => `company/${s}`), ...LEGAL_SLUGS.map((s) => `legal/${s}`)];
const copyOf = (f: string, l: 'en' | 'ar') => (f.startsWith('company/') ? companyCopy : legalCopy)(f.split('/')[1], l)!;
const pageOf = (f: string) => ({ id: f.replace('company/', '').replace('/', '-'), path: f.replace('company/', ''), group: 'company' as const, icon: 'about' as const });
const html = (f: string, l: 'en' | 'ar') => renderToStaticMarkup(createElement(DocView, { locale: l, page: pageOf(f), copy: copyOf(f, l) }));
const words = (c: DocCopy) => JSON.stringify(c);

afterEach(() => { vi.doUnmock('../../content/legal-state.json'); vi.resetModules(); });

describe('company pages and legal drafts: copy', () => {
  it('exists in English and Arabic with the same sections and gaps', () => {
    for (const f of FILES) {
      const [en, ar] = LOCALES.map((l) => copyOf(f, l));
      expect(ar.sections.map((s) => [s.id, s.gap, s.body?.length, s.list?.length, s.links?.length, s.downloads?.length]), f)
        .toEqual(en.sections.map((s) => [s.id, s.gap, s.body?.length, s.list?.length, s.links?.length, s.downloads?.length]));
    }
  });

  it('holds no text in a gap section, and names a repository source for every other section', () => {
    for (const f of FILES) {
      const file = readResource<DocCopy>(f) as unknown as { en: DocCopy; sources: Record<string, string> };
      for (const s of file.en.sections) {
        if (s.gap) expect([s.body, s.list, s.links, s.downloads], `${f}#${s.id}`).toEqual([undefined, undefined, undefined, undefined]);
        else expect(existsSync(path.join(REPO, file.sources[s.id] ?? 'missing')), `${f}#${s.id}`).toBe(true);
      }
    }
  });

  it('gives hello@seshna.com as the only address, names no price or customer, and keeps the name in Latin letters', () => {
    for (const f of FILES) {
      for (const l of LOCALES) {
        const all = words(copyOf(f, l));
        expect([...all.matchAll(/[\w.+-]+@[\w-]+\.[a-z]+/gi)].map((m) => m[0]).filter((a) => a !== 'hello@seshna.com'), f).toEqual([]);
        expect(all, f).not.toMatch(new RegExp(['(SAR|AED|EGP|QAR|USD|\\$)\\s?\\d', 'fra' + 'ppe', 'erp' + 'next', 'سيشنا', 'سشنا'].join('|'), 'i'));
      }
    }
  });

  it('points downloads at brand files the build copies', () => {
    for (const s of companyCopy('press', 'en')!.sections) for (const d of s.downloads ?? []) expect(existsSync(path.join(REPO, 'docs/brand/logo', d.file)), d.file).toBe(true);
  });
});

describe('rendered pages', () => {
  it('show every written section and leave every gap out', () => {
    for (const f of FILES) {
      for (const l of LOCALES) {
        const out = html(f, l);
        for (const s of copyOf(f, l).sections) expect(out.includes(`id="d-${s.id}"`), `${f} ${l} ${s.id}`).toBe(!s.gap);
        for (const s of copyOf(f, l).sections) if (s.gap) expect(out, `${f} ${l}`).not.toContain(s.gap);
      }
    }
  });

  it('links inside the same language', () => {
    expect(html('company/about', 'ar')).toMatch(/href="\/ar\/trust\/?"/);
    expect(html('company/press', 'en')).toContain('href="/brand/lockup-primary.svg"');
    expect(html('company/press', 'ar')).toContain('download');
  });
});

describe('legal publishing switch', () => {
  it('needs both the founder switch and the lawyer mark', () => {
    expect(isLive({ status: CHECKED, published: true })).toBe(true);
    expect(isLive({ status: DRAFT, published: true })).toBe(false);
    expect(isLive({ status: CHECKED, published: false })).toBe(false);
    expect(isLive(undefined)).toBe(false);
  });

  it('today holds six unpublished drafts: no route, no sitemap entry, no hub', () => {
    expect(Object.keys(legalState).sort()).toEqual([...LEGAL_SLUGS].sort());
    for (const s of Object.values(legalState)) expect(s).toEqual({ status: DRAFT, published: false });
    expect(ROUTED_PAGES.filter((p) => p.group === 'legal')).toEqual([]);
    for (const l of LOCALES) expect(sitemapXml(l)).not.toContain('/legal/');
  });

  it('keeps the demo form free of a link to an unpublished privacy page', () => {
    for (const l of LOCALES) expect(renderToStaticMarkup(createElement(ContactPage, { locale: l, page: pageById('contact')! }))).not.toContain('legal/privacy');
  });

  it('routes a checked and switched-on draft, with its hub, and only that one', async () => {
    vi.doMock('../../content/legal-state.json', () => ({ default: { ...legalState, privacy: { status: CHECKED, published: true }, terms: { status: DRAFT, published: true } } }));
    vi.resetModules();
    const { ROUTED_PAGES: routed } = await import('../site/pages');
    expect(routed.filter((p) => p.group === 'legal').map((p) => p.path)).toEqual(['legal', 'legal/privacy']);
    const { ContactPage: Contact } = await import('../components/site/ContactPage');
    expect(renderToStaticMarkup(createElement(Contact, { locale: 'en', page: routed.find((p) => p.id === 'contact')! }))).toMatch(/href="\/en\/legal\/privacy\/?"/);
  });
});
