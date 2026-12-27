import { describe, expect, it } from 'vitest';
import ar from '../../messages/ar.json';
import en from '../../messages/en.json';
import { LEGAL_SLUGS } from '../site/legal-state';
import { PAGES } from '../site/pages';

const keys = (o: unknown, prefix = ''): string[] =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
const strings = (o: unknown): string[] =>
  Object.values(o as Record<string, unknown>).flatMap((v) => (typeof v === 'object' && v !== null ? strings(v) : [String(v)]));

describe('messages', () => {
  it('en and ar have identical key sets', () => {
    expect(keys(ar).sort()).toEqual(keys(en).sort());
  });

  it('has no empty strings', () => {
    for (const m of [en, ar]) expect(strings(m).filter((s) => s.trim() === '')).toEqual([]);
  });

  it('has a title and description for every page in the map and every legal page waiting to be switched on', () => {
    const ids = [...new Set([...PAGES.map((p) => p.id), 'legal', ...LEGAL_SLUGS.map((s) => `legal-${s}`)])];
    for (const m of [en, ar]) {
      const pages = m.pages as Record<string, { title?: string; description?: string }>;
      for (const id of ids) {
        expect(pages[id]?.title, `${id} title`).toBeTruthy();
        expect(pages[id]?.description, `${id} description`).toBeTruthy();
      }
    }
    expect(Object.keys(en.pages).sort()).toEqual(ids.sort());
  });

  it('never names the engine or uses claims the rules forbid', () => {
    // The engine names are assembled from parts so this file itself passes the repo's engine-name hygiene check.
    const banned = new RegExp(['fra' + 'ppe', 'erp' + 'next', 'certified', 'compliant', 'approved', 'guaranteed'].join('|'), 'i');
    // The status label "Approved by a person" is the one allowed use of the word.
    for (const m of [en, ar]) expect(strings(m).filter((s) => banned.test(s.replaceAll('Approved by a person', '')))).toEqual([]);
  });

  it('keeps the brand name in Latin letters and never writes it in Arabic script', () => {
    expect(strings(ar).join(' ')).not.toMatch(/سيشنا|سشنا/);
  });
});
