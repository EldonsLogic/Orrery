import { describe, expect, it } from 'vitest';
import { COUNTRY_CODES, contentSlugs, copyFileFor, readPageFile, PRODUCT_SLUGS, type CountryCopy, type SolutionCopy } from '../site/content';
import { PAGES } from '../site/pages';
import { neighbours } from '../site/solutions';
import { richParts, stripRich } from '../site/rich';

const shape = (o: unknown, p = ''): string[] => {
  if (Array.isArray(o)) return [...new Set(o.flatMap((v) => shape(v, `${p}[]`)))];
  if (o && typeof o === 'object') return Object.entries(o).flatMap(([k, v]) => shape(v, `${p}.${k}`));
  return [`${p}:${typeof o}`];
};
const texts = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(texts) : o && typeof o === 'object' ? Object.values(o).flatMap(texts) : typeof o === 'string' ? [o] : [];
const moduleSlugs = PAGES.filter((p) => p.group === 'module').map((p) => p.path.split('/')[1]);
const solutionPages = PAGES.filter((p) => p.group === 'solution');
const countryPages = PAGES.filter((p) => p.group === 'country');
const filesFor = (pages: typeof PAGES) => pages.map((p) => copyFileFor(p.path)!);

describe('page content files', () => {
  it('has a file for every module and product page', () => {
    const slugs = contentSlugs();
    for (const s of [...moduleSlugs, ...PRODUCT_SLUGS]) expect(slugs, s).toContain(s);
  });

  it('has a copy file for every solution page, and no stray files', () => {
    const slugs = contentSlugs();
    for (const f of filesFor(solutionPages)) expect(slugs, f).toContain(f);
    const known = [...moduleSlugs, ...PRODUCT_SLUGS, ...filesFor(solutionPages), ...filesFor(countryPages)];
    expect(slugs.filter((s) => !known.includes(s))).toEqual([]);
  });

  // Country copy is written separately and may land after the template: a missing file skips that country, loudly.
  it.each(countryPages.map((p) => [p.path, copyFileFor(p.path)!]))('has a copy file for %s (skipped while the file is pending)', (path, file) => {
    if (!contentSlugs().includes(file)) {
      console.warn(`SKIPPED: ${file}.json is not written yet (${path})`);
      return;
    }
    expect(readPageFile<unknown>(file)).toBeDefined();
  });

  it('resolves the colliding manufacturing slug by page path', () => {
    expect(copyFileFor('modules/manufacturing')).toBe('manufacturing');
    expect(copyFileFor('solutions/manufacturing')).toBe('solution-manufacturing');
    expect(copyFileFor('accountants')).toBe('accountants');
    expect(copyFileFor('countries/qatar')).toBe('country-qatar');
    expect(copyFileFor('pricing')).toBeUndefined();
  });

  it('has en and ar blocks with the same keys, and no empty strings', () => {
    for (const slug of contentSlugs()) {
      const f = readPageFile<Record<string, unknown>>(slug)!;
      expect(f.slug).toBe(slug.replace(/^(solution|country)-/, ''));
      expect(shape(f.ar), slug).toEqual(shape(f.en));
      // An obligation's optional `date` may be "" (no date); every other string must be filled.
      const filled = (v: unknown) => JSON.parse(JSON.stringify(v, (k, x) => (k === 'date' && x === '' ? undefined : x)));
      for (const l of ['en', 'ar'] as const) expect(texts(filled(f[l])).filter((t) => !t.trim()), `${slug} ${l}`).toEqual([]);
    }
  });

  it('gives modules four countries, valid works-with slugs, and only <bdi> as markup', () => {
    for (const slug of moduleSlugs) {
      const f = readPageFile<{ countries: Record<string, string>; worksWith: string[]; faq: unknown[] }>(slug)!;
      for (const l of ['en', 'ar'] as const) {
        expect(Object.keys(f[l].countries), slug).toEqual([...COUNTRY_CODES]);
        for (const w of f[l].worksWith) expect(moduleSlugs, `${slug} -> ${w}`).toContain(w);
        expect(f[l].faq.length).toBeGreaterThan(0);
      }
    }
    for (const slug of contentSlugs()) {
      const f = readPageFile<unknown>(slug)!;
      for (const t of texts(f)) expect(stripRich(t), slug).not.toMatch(/[<>]/);
    }
  });

  it('gives every solution page valid module slugs, an example and a FAQ', () => {
    for (const p of solutionPages) {
      const f = readPageFile<SolutionCopy>(copyFileFor(p.path)!)!;
      expect((f as { kind?: string }).kind, p.path).toBe('solution');
      for (const l of ['en', 'ar'] as const) {
        for (const m of f[l].blueprint.modules) expect(moduleSlugs, `${p.path} -> ${m.slug}`).toContain(m.slug);
        expect(f[l].blueprint.modules.map((m) => m.slug), p.path).toEqual(f.en.blueprint.modules.map((m) => m.slug));
        expect(f[l].monthInLife.length, p.path).toBeGreaterThan(0);
        expect(f[l].example.rows.length, p.path).toBeGreaterThan(0);
        expect(f[l].faq.length, p.path).toBeGreaterThan(0);
      }
    }
  });

  it('gives every country page that has copy valid sources, dates and module slugs', () => {
    for (const p of countryPages) {
      const file = copyFileFor(p.path)!;
      if (!contentSlugs().includes(file)) continue;
      const f = readPageFile<CountryCopy>(file)!;
      expect((f as { kind?: string }).kind, p.path).toBe('country');
      for (const l of ['en', 'ar'] as const) {
        expect(f[l].obligations.length, p.path).toBeGreaterThan(0);
        for (const o of f[l].obligations) {
          expect(o.sourceUrl, `${p.path} ${o.item}`).toMatch(/^https:\/\/[^\s]+$/);
          expect(o.verifiedOn, `${p.path} ${o.item}`).toMatch(/^\d{4}-\d{2}-\d{2}$/);
        }
        for (const c of f[l].covers) expect(moduleSlugs, `${p.path} -> ${c.module}`).toContain(c.module);
      }
    }
  });

  it('links previous and next within industries and within roles, and leaves accountants alone', () => {
    const pair = (path: string) => { const n = neighbours(PAGES.find((p) => p.path === path)!); return n && [n.prev.path, n.next.path]; };
    expect(pair('solutions/trading-and-distribution')).toEqual(['solutions/professional-services', 'solutions/wholesale']);
    expect(pair('solutions/owners')).toEqual(['solutions/sales-teams', 'solutions/finance-teams']);
    expect(pair('accountants')).toBeUndefined();
  });

  it('never writes the brand name in Arabic script', () => {
    for (const slug of contentSlugs()) expect(texts(readPageFile<unknown>(slug)!.ar).join(' ')).not.toMatch(/سيشنا|سشنا/);
  });
});

describe('rich text', () => {
  it('splits <bdi> out and leaves any other markup as plain text', () => {
    expect(richParts('a <bdi>Seshna</bdi> <b>x</b>')).toEqual([
      { text: 'a ', bdi: false }, { text: 'Seshna', bdi: true }, { text: ' <b>x</b>', bdi: false },
    ]);
    expect(stripRich('<bdi>Sesh</bdi> drafts')).toBe('Sesh drafts');
  });
});
