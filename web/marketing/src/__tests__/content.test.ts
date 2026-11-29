import { describe, expect, it } from 'vitest';
import { COUNTRY_CODES, contentSlugs, readPageFile, PRODUCT_SLUGS } from '../site/content';
import { PAGES } from '../site/pages';
import { richParts, stripRich } from '../site/rich';

const shape = (o: unknown, p = ''): string[] => {
  if (Array.isArray(o)) return [...new Set(o.flatMap((v) => shape(v, `${p}[]`)))];
  if (o && typeof o === 'object') return Object.entries(o).flatMap(([k, v]) => shape(v, `${p}.${k}`));
  return [`${p}:${typeof o}`];
};
const texts = (o: unknown): string[] =>
  Array.isArray(o) ? o.flatMap(texts) : o && typeof o === 'object' ? Object.values(o).flatMap(texts) : typeof o === 'string' ? [o] : [];
const moduleSlugs = PAGES.filter((p) => p.group === 'module').map((p) => p.path.split('/')[1]);

describe('page content files', () => {
  it('has a file for every module and product page', () => {
    const slugs = contentSlugs();
    for (const s of [...moduleSlugs, ...PRODUCT_SLUGS]) expect(slugs, s).toContain(s);
    expect(slugs.sort()).toEqual([...moduleSlugs, ...PRODUCT_SLUGS].sort());
  });

  it('has en and ar blocks with the same keys, and no empty strings', () => {
    for (const slug of contentSlugs()) {
      const f = readPageFile<Record<string, unknown>>(slug)!;
      expect(f.slug).toBe(slug);
      expect(shape(f.ar), slug).toEqual(shape(f.en));
      for (const l of ['en', 'ar'] as const) expect(texts(f[l]).filter((t) => !t.trim()), `${slug} ${l}`).toEqual([]);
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
