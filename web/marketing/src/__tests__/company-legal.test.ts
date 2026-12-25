import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import legalState from '../../content/legal-state.json';
import { DocView } from '../components/site/resource/DocView';
import { ContactPage } from '../components/site/ContactPage';
import { COMPANY_SLUGS, companyCopy, legalCopy, type DocCopy } from '../site/docs';
import { checkExport } from '../../scripts/check-export-legal.mjs';
import { CHECKED, digest, DRAFT, isLive, LEGAL_SLUGS as GATE_SLUGS, liveSlugs, ROOT } from '../../scripts/legal-gate.mjs';
import { LEGAL_SLUGS } from '../site/legal-state';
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

const temps: string[] = [];
const temp = () => { const d = mkdtempSync(path.join(tmpdir(), 'legal-')); temps.push(d); return d; };
afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); for (const d of temps.splice(0)) rmSync(d, { recursive: true, force: true }); });

/** A page file with no gap, and the entry a lawyer and a founder would write for it. */
const full = (body = 'A sentence of the privacy draft that stands nowhere else.') =>
  JSON.stringify({ en: { sections: [{ id: 'a', heading: 'A', body: [body] }] }, ar: { sections: [{ id: 'a', heading: 'أ', body: ['ب'] }] } });
const entry = (text: string) => ({ status: CHECKED, published: true, checked: { by: 'A. Lawyer', date: '2027-01-01', sha256: digest(text) } });
/** A copy of this site's content, to switch pages on without touching the real files. */
function site(edit: (root: string) => void) {
  const root = temp();
  for (const d of ['content', 'messages']) cpSync(path.join(ROOT, d), path.join(root, d), { recursive: true });
  edit(root);
  return root;
}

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
        else if (file.sources[s.id] !== 'new rule, for counsel') expect(existsSync(path.join(REPO, file.sources[s.id] ?? 'missing')), `${f}#${s.id}`).toBe(true);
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

describe('draft marks', () => {
  it('stand on every legal file in its language, shown on the page, with no review date', () => {
    for (const slug of LEGAL_SLUGS) {
      expect(legalCopy(slug, 'en')!.draft).toBe('Draft. Not reviewed by a lawyer.');
      expect(legalCopy(slug, 'ar')!.draft).toBe('مسودة. لم يراجعها محامٍ.');
      for (const l of LOCALES) {
        expect(legalCopy(slug, l)!.reviewed, slug).toBeUndefined();
        expect(html(`legal/${slug}`, l)).toContain(legalCopy(slug, l)!.draft);
      }
    }
  });
});

describe('Latin terms in the Arabic drafts', () => {
  it('are isolated from the right-to-left text', () => {
    for (const slug of LEGAL_SLUGS) {
      const c = legalCopy(slug, 'ar')!;
      const shown = [c.h1, c.answer, c.draft!, ...c.sections.filter((x) => !x.gap).flatMap((x) => [x.heading, ...(x.body ?? []), ...(x.list ?? []), ...(x.links ?? []).map((k) => k.label)])];
      for (const text of shown) expect(text.replace(/<bdi>.*?<\/bdi>|\{assistant\}/g, ''), slug).not.toMatch(/[A-Za-z]/);
    }
  });
});

describe('legal publishing switch', () => {
  it('needs the founder switch, the lawyer mark, the digest of this very text and no open gap', () => {
    const text = full();
    const ok = entry(text);
    expect(isLive(ok, text)).toBe(true);
    expect(isLive({ ...ok, published: false }, text)).toBe(false);
    expect(isLive({ ...ok, status: DRAFT }, text)).toBe(false);
    expect(isLive({ ...ok, checked: undefined }, text)).toBe(false);
    expect(isLive({ ...ok, checked: { ...ok.checked, by: ' ' } }, text)).toBe(false);
    expect(isLive({ ...ok, checked: { ...ok.checked, date: '' } }, text)).toBe(false);
    expect(isLive(ok, full('Edited after the check, so the lawyer never read it.'))).toBe(false);
    const gapped = JSON.stringify({ ...JSON.parse(text), ar: { sections: [{ id: 'a', heading: 'أ', gap: 'open' }] } });
    expect(isLive(entry(gapped), gapped)).toBe(false);
    expect(isLive(undefined, text)).toBe(false);
  });

  it('keeps a page with open gaps off the site even when both marks are set', () => {
    const root = site((r) => {
      const text = readFileSync(path.join(r, 'content/resources/legal/privacy.json'), 'utf8');
      writeFileSync(path.join(r, 'content/legal-state.json'), JSON.stringify({ privacy: entry(text) }));
    });
    expect(liveSlugs(root)).toEqual([]);
  });

  it('today holds six unpublished drafts: no route, no sitemap entry, no hub', () => {
    expect(GATE_SLUGS).toEqual([...LEGAL_SLUGS]);
    expect(Object.keys(legalState)).toEqual([...LEGAL_SLUGS]);
    for (const s of Object.values(legalState)) expect(s).toEqual({ status: DRAFT, published: false });
    expect(liveSlugs()).toEqual([]);
    expect(ROUTED_PAGES.filter((p) => p.group === 'legal')).toEqual([]);
    for (const l of LOCALES) expect(sitemapXml(l)).not.toContain('/legal/');
  });

  it('keeps the demo form free of a link to an unpublished privacy page', () => {
    for (const l of LOCALES) expect(renderToStaticMarkup(createElement(ContactPage, { locale: l, page: pageById('contact')! }))).not.toContain('legal/privacy');
  });

  it('routes a live page, with its hub and the privacy link, and only that one', async () => {
    vi.stubEnv('LIVE_LEGAL', 'privacy');
    vi.resetModules();
    const { ROUTED_PAGES: routed } = await import('../site/pages');
    expect(routed.filter((p) => p.group === 'legal').map((p) => p.path)).toEqual(['legal', 'legal/privacy']);
    const { ContactPage: Contact } = await import('../components/site/ContactPage');
    expect(renderToStaticMarkup(createElement(Contact, { locale: 'en', page: routed.find((p) => p.id === 'contact')! }))).toMatch(/href="\/en\/legal\/privacy\/?"/);
  });
});

describe('the check on the built export', () => {
  const output = (files: Record<string, string>) => {
    const out = temp();
    for (const [f, text] of Object.entries(files)) { mkdirSync(path.dirname(path.join(out, f)), { recursive: true }); writeFileSync(path.join(out, f), text); }
    return out;
  };
  const sentence = (l: 'en' | 'ar') => legalCopy('cookies', l)!.sections.find((s) => s.id === 'storage')!.body![0];

  it('passes an export without the drafts', () => {
    expect(checkExport(output({ 'en/about/index.html': `<p>${legalCopy('privacy', 'en')!.sections.find((s) => s.id === 'use')!.body![0]}</p>` }))).toEqual([]);
  });

  it('passes a live page that repeats a sentence of a page that is still a draft', () => {
    for (const l of LOCALES) {
      const device = legalCopy('privacy', l)!.sections.find((s) => s.id === 'device')!;
      expect(device.body![0], 'the two pages share this sentence').toContain(legalCopy('cookies', l)!.answer);
    }
    const root = site((r) => {
      const file = path.join(r, 'content/resources/legal/privacy.json');
      const copy = JSON.parse(readFileSync(file, 'utf8'));
      for (const l of LOCALES) copy[l].sections = copy[l].sections.filter((s: { gap?: string }) => !s.gap);
      writeFileSync(file, JSON.stringify(copy));
      writeFileSync(path.join(r, 'content/legal-state.json'), JSON.stringify({ privacy: entry(JSON.stringify(copy)) }));
    });
    expect(liveSlugs(root)).toEqual(['privacy']);
    const shared = LOCALES.map((l) => legalCopy('privacy', l)!.sections.find((s) => s.id === 'device')!.body![0]);
    const privacy = { 'en/legal/privacy/index.html': `<p>${shared[0]}</p>`, 'ar/legal/privacy/index.html': `<p>${shared[1]}</p>` };
    expect(checkExport(output(privacy), root)).toEqual([]);
    const leaked = checkExport(output({ ...privacy, 'en/contact/index.html': `<p>${sentence('en')}</p>` }), root);
    expect(leaked).toHaveLength(1);
    expect(leaked[0]).toContain('text of cookies');
  });

  it('turns red on a link to the legal hub while no page is live', () => {
    for (const link of ['<a href="/en/legal/">', '<a href="/ar/legal">', 'push(\\"/en/legal/\\")', '<loc>https://seshna.com/en/legal/</loc>']) {
      expect(checkExport(output({ 'en/about/index.html': link })), link).not.toEqual([]);
    }
    expect(checkExport(output({ 'en/about/index.html': '<a href="/en/legalese/">' }))).toEqual([]);
  });

  it('turns red on a draft page, its address, its text in either language or a status string', () => {
    for (const files of [
      { 'ar/legal/terms/index.html': '' },
      { 'en/legal/index.html': '' },
      { 'sitemap-en.xml': '<loc>https://seshna.com/en/legal/dpa/</loc>' },
      { 'en/contact/index.html': `<p>${sentence('en')}</p>` },
      { '_next/static/a.js': `x=${JSON.stringify(sentence('ar')).replace(/[\u0600-\u06FF]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`)}` },
      { '_next/static/b.js': `s="${DRAFT}"` },
    ] as Record<string, string>[]) expect(checkExport(output(files)), Object.keys(files)[0]).not.toEqual([]);
  });

  it('is part of the build', () => {
    expect(JSON.parse(readFileSync(path.join(ROOT, 'package.json'), 'utf8')).scripts.build).toContain('node scripts/check-export-legal.mjs out');
  });
});
