import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import ar from './messages/ar.json';
import en from './messages/en.json';

const dir = __dirname;
const keys = (o: unknown, p = ''): string[] =>
  Object.entries(o as Record<string, unknown>).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? keys(v, `${p}${k}.`) : [`${p}${k}`],
  );
const leaves = (o: unknown): string[] =>
  Object.values(o as Record<string, unknown>).flatMap((v) => (typeof v === 'object' && v !== null ? leaves(v) : [String(v)]));
const source = (ext: string) =>
  readdirSync(dir)
    .filter((f) => f.endsWith(ext) && !f.endsWith('.test.ts'))
    .map((f) => readFileSync(join(dir, f), 'utf8'));

describe('module template i18n', () => {
  it('has the same keys in ar and en', () => {
    expect(keys(ar).sort()).toEqual(keys(en).sort());
  });
  it('has no empty strings', () => {
    expect([...leaves(ar), ...leaves(en)].filter((s) => s.trim() === '')).toEqual([]);
  });
  it('uses the same {placeholders} in both languages', () => {
    const ph = (o: unknown) => leaves(o).map((s) => (s.match(/\{\w+\}/g) ?? []).sort().join(','));
    expect(ph(ar)).toEqual(ph(en));
  });
  it('keeps Arabic text Arabic', () => {
    for (const s of leaves(ar)) expect(s).toMatch(/[؀-ۿ]/);
  });
});

describe('module template tokens and names', () => {
  it('uses tokens only in CSS: no hex, rgb, hsl or font names', () => {
    for (const css of source('.css')) {
      expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|font-family/);
    }
  });
  it('shows no engine name to customers', () => {
    const all = [...source('.css'), ...source('.ts'), ...source('.tsx'), JSON.stringify(ar), JSON.stringify(en)].join('\n');
    const names = ['fra' + 'ppe', 'erp' + 'next'];
    for (const n of names) expect(all.toLowerCase()).not.toContain(n);
  });
});

describe('module template screen', () => {
  it('isolates tenant data with bdi and does not promise a loading state', () => {
    const tsx = readFileSync(join(dir, 'Screen.tsx'), 'utf8');
    expect(tsx).toContain('<bdi>{r.name}</bdi>');
    expect(tsx).not.toMatch(/loading, empty/);
  });
});
