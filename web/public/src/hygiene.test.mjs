import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { scanText } from '../../scripts/check-tokens-only.mjs';
import { messages } from './i18n.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const files = (d) => readdirSync(d).flatMap((n) => {
  if (n === 'node_modules') return [];
  const p = join(d, n);
  return statSync(p).isDirectory() ? files(p) : [p];
});
const keysOf = (o, pre = '') => Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' ? keysOf(v, `${pre}${k}.`) : [`${pre}${k}`])).sort();

test('Arabic and English messages have the same keys and no empty values', () => {
  assert.deepEqual(keysOf(messages.ar), keysOf(messages.en));
  for (const l of ['ar', 'en']) for (const k of keysOf(messages[l])) assert.ok(k.split('.').reduce((v, p) => v[p], messages[l]).trim());
});

test('brand is Latin letters in both languages', () => {
  assert.equal(messages.ar.brand, 'Seshna');
  assert.equal(messages.en.brand, 'Seshna');
});

test('css and code: tokens only, logical properties only (same rules as the apps)', () => {
  const found = files(root).filter((f) => /\.(css|mjs)$/.test(f) && !/\.test\.mjs$/.test(f) && !/static\/tokens/.test(f))
    .flatMap((f) => scanText(readFileSync(f, 'utf8'), f));
  assert.deepEqual(found, []);
});

test('no scripts, inline styles or colour literals in rendered markup sources; no engine names anywhere shipped', () => {
  const shipped = files(root).filter((f) => !/\.test\.mjs$|node_modules|README\.md/.test(f) && /\.(mjs|json|css)$/.test(f));
  for (const f of shipped) assert.doesNotMatch(readFileSync(f, 'utf8'), /frappe|erpnext|hrms|webshop/i, f);
  assert.doesNotMatch(readFileSync(join(root, 'src/render.mjs'), 'utf8'), /<script|style="/);
});

test('deploy config is separate from the app: own vercel.json, noindex, no shared output', () => {
  const v = JSON.parse(readFileSync(join(root, 'vercel.json'), 'utf8'));
  assert.equal(v.outputDirectory, 'static');
  assert.ok(JSON.stringify(v.headers).includes('noindex'));
  const app = JSON.parse(readFileSync(join(root, '../app/vercel.json'), 'utf8'));
  assert.notEqual(v.outputDirectory, app.outputDirectory);
});

test('secrets are never committed: keys come only from the environment', () => {
  const api = readFileSync(join(root, 'api/index.mjs'), 'utf8');
  assert.match(api, /process\.env\.PUBLIC_LINK_KEYS|env\.PUBLIC_LINK_KEYS/);
});
