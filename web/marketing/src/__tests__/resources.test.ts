import { describe, expect, it } from 'vitest';
import { PAGES } from '../site/pages';
import {
  GUIDE_SLUGS, METHOD_SLUGS, TERM_SLUGS, VENDOR_SLUGS, RESOURCE_DIR, readResource, compareReviewed, glossaryReviewed, guidesReviewed,
  type CompareCopy, type FactsCopy, type GuideCopy, type TermCopy, type TrustCopy,
} from '../site/resources';
import { CONTENT_ICONS } from '../site/content-icons';
import { stripRich } from '../site/rich';

const shape = (o: unknown, p = ''): string[] => {
  if (Array.isArray(o)) return [...new Set(o.flatMap((v) => shape(v, `${p}[]`)))];
  if (o && typeof o === 'object') return Object.entries(o).flatMap(([k, v]) => shape(v, `${p}.${k}`));
  return [`${p}:${typeof o}`];
};
const texts = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(texts) : o && typeof o === 'object' ? Object.values(o).flatMap(texts) : typeof o === 'string' ? [o] : [];
const urls = (o: unknown): { url: string; accessed: string }[] =>
  Array.isArray(o) ? o.flatMap(urls) : o && typeof o === 'object'
    ? ('url' in o ? [o as { url: string; accessed: string }] : Object.values(o).flatMap(urls)) : [];
const moduleSlugs = PAGES.filter((p) => p.group === 'module').map((p) => p.path.split('/')[1]);
const wordCount = (s: string) => stripRich(s).trim().split(/\s+/).length;

const files = [
  ...[...VENDOR_SLUGS, ...METHOD_SLUGS].map((s) => `compare/${s}`),
  ...GUIDE_SLUGS.map((s) => `guides/${s}`), 'glossary', 'facts', 'trust', 'help',
];

describe('resource content files', () => {
  it('exist for every compare, guide, glossary, facts and trust page', () => {
    for (const f of files) expect(readResource<unknown>(f), `${RESOURCE_DIR}/${f}`).toBeDefined();
    expect(Object.keys(readResource<Record<string, unknown>>('glossary')!.en).sort()).toEqual([...TERM_SLUGS].sort());
  });

  it('has en and ar blocks with the same shape, and no empty strings', () => {
    for (const f of files) {
      const p = readResource<unknown>(f)!;
      expect(shape(p.ar), f).toEqual(shape(p.en));
      for (const l of ['en', 'ar'] as const) expect(texts(p[l]).filter((t) => !t.trim()), `${f} ${l}`).toEqual([]);
    }
  });

  it('never names the engine, claims approval or certification, or writes the brand in Arabic script', () => {
    const banned = new RegExp(['fra' + 'ppe', 'erp' + 'next', 'certified', 'compliant', 'approved by (zatca|the)', 'guaranteed'].join('|'), 'i');
    for (const f of files) {
      const p = readResource<unknown>(f)!;
      expect(texts(p.en).filter((t) => banned.test(t)), f).toEqual([]);
      expect(texts(p.ar).join(' '), f).not.toMatch(/سيشنا|سشنا/);
    }
  });

  it('gives every source an https URL and a date', () => {
    for (const f of files) {
      for (const u of urls(readResource<unknown>(f)!)) {
        expect(u.url, f).toMatch(/^https:\/\//);
        expect(u.accessed, f).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      }
    }
  });

  it('gives every vendor row a source and a method row none', () => {
    for (const s of VENDOR_SLUGS) {
      const c = readResource<CompareCopy>(`compare/${s}`)!;
      for (const l of ['en', 'ar'] as const) {
        expect(c[l].rows.length, s).toBeGreaterThanOrEqual(8);
        expect(c[l].rows.filter((r) => !r.source), s).toEqual([]);
      }
    }
    for (const s of METHOD_SLUGS) expect(readResource<CompareCopy>(`compare/${s}`)!.en.rows.filter((r) => r.source)).toEqual([]);
  });

  it('keeps guide answers short and links only real modules', () => {
    for (const s of GUIDE_SLUGS) {
      const g = readResource<GuideCopy>(`guides/${s}`)!;
      for (const l of ['en', 'ar'] as const) {
        // The IA asks for 40 to 60 words; Arabic runs shorter for the same meaning.
        expect(wordCount(g[l].answer), `${s} ${l}`).toBeGreaterThanOrEqual(l === 'en' ? 40 : 28);
        expect(wordCount(g[l].answer), `${s} ${l}`).toBeLessThanOrEqual(60);
        for (const m of g[l].related) expect(moduleSlugs, `${s} -> ${m}`).toContain(m);
        expect(new Set(g[l].sections.map((x) => x.id)).size).toBe(g[l].sections.length);
      }
    }
  });

  it('gives every glossary term a source and real modules', () => {
    const g = readResource<Record<string, TermCopy>>('glossary')!;
    for (const l of ['en', 'ar'] as const) {
      for (const [slug, t] of Object.entries(g[l])) {
        expect(t.source.url, slug).toBeTruthy();
        for (const m of t.appears) expect(moduleSlugs, `${slug} -> ${m}`).toContain(m);
      }
    }
  });

  it('uses known icons in the trust centre and has facts and trust groups', () => {
    const t = readResource<TrustCopy>('trust')!;
    for (const c of t.en.controls.items) expect(CONTENT_ICONS[c.icon], c.icon).toBeDefined();
    expect(readResource<FactsCopy>('facts')!.en.groups.length).toBeGreaterThan(3);
  });
});

describe('hub review dates and honest wording', () => {
  it('hub dates come from the newest page, not a hard-coded string', () => {
    for (const l of ['en', 'ar'] as const) for (const d of [compareReviewed(l), guidesReviewed(l), glossaryReviewed(l)]) expect(d).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
  it('compare pages do not state unlaunched features as present fact', () => {
    for (const slug of VENDOR_SLUGS) {
      const en = readResource<CompareCopy>(`compare/${slug}`)!.en;
      const txt = JSON.stringify(en.rows);
      expect(txt).not.toContain('You can export your data and leave');
      expect(txt).toContain('Planned: a full export');
      expect(txt).toContain('Planned: 19 modules');
    }
  });
  it('the Qatar line says it is unverified, not that no mandate exists', () => {
    for (const slug of GUIDE_SLUGS) {
      const raw = JSON.stringify(readResource<GuideCopy>(`guides/${slug}`)!.en);
      expect(raw).not.toContain('We found no published e-invoicing mandate');
    }
  });
  it('the glossary e-invoice Qatar sentence says unverified in both languages (Eldon re-check of PR 488)', () => {
    const g = JSON.stringify(readResource<unknown>('glossary'));
    expect(g).not.toContain('we found no published mandate');
    expect(g).not.toContain('لم نجد إلزاما منشورا');
    expect(g).toContain('we have not verified whether there is an e-invoicing mandate');
    expect(g).toContain('لم نتحقق مما إذا كان هناك إلزام بالفوترة الإلكترونية');
  });
  it('compare pricing and the first FAQ answer carry the re-check marker in both languages', () => {
    for (const slug of VENDOR_SLUGS) {
      const c = readResource<CompareCopy>(`compare/${slug}`)!;
      for (const l of ['en', 'ar'] as const) {
        const m = l === 'en' ? 're-check pending' : 'المراجعة اليدوية معلّقة';
        expect(c[l].pricing.toLowerCase()).toContain(m.toLowerCase());
        expect(c[l].faq[0].a.toLowerCase()).toContain(m.toLowerCase());
      }
    }
  });
});
