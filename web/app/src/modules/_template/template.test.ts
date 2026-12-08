import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { TemplateScreen, type Translate } from './Screen';
import { templateRows, type TemplateRow } from './fixture';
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
  it('requires explicit rows, so sample records never appear by default', () => {
    expect(readFileSync(join(dir, 'Screen.tsx'), 'utf8')).not.toMatch(/rows = |rows\?:|import \{[^}]*templateRows/);
  });
});

const translator = (m: unknown): Translate => (key) => {
  const v = key.split('.').reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], m);
  if (typeof v !== 'string') throw new Error(`missing message ${key}`);
  return v;
};

describe.each([
  ['en', en],
  ['ar', ar],
])('module template screen rendering (%s)', (_name, m) => {
  const t = translator(m);
  const html = (props: { allowed: boolean; rows: readonly TemplateRow[] }) => renderToStaticMarkup(createElement(TemplateScreen, { t, ...props }));
  it('shows the denied message and no table when not allowed', () => {
    const out = html({ allowed: false, rows: templateRows });
    expect(out).toContain(t('denied'));
    expect(out).not.toContain('<table');
    expect(out).not.toContain(templateRows[0].name);
  });
  it('shows the empty message and no table when allowed with no rows', () => {
    const out = html({ allowed: true, rows: [] });
    expect(out).toContain(t('empty'));
    expect(out).not.toContain('<table');
  });
  it('shows every row, the translated status and the headings when filled', () => {
    const out = html({ allowed: true, rows: templateRows });
    expect(out).toContain(t('title'));
    for (const c of ['reference', 'name', 'status']) expect(out).toContain(t(`columns.${c}`));
    for (const r of templateRows) {
      expect(out).toContain(`<bdi>${r.name}</bdi>`);
      expect(out).toContain(t(`status.${r.status}`));
    }
    expect(out).not.toContain(t('empty'));
  });
});
