import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { ratio } from '../../scripts/check-contrast.mjs';
import { scanCss, definedIn } from '../../scripts/check-css-vars.mjs';
import { scanText as scanDirection } from '../../scripts/check-rtl-css.mjs';
import { scanText as scanTokens } from '../../scripts/check-tokens-only.mjs';
import { STYLES, createAssets, themeCss } from './brand.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));
const stores = JSON.parse(readFileSync(`${root}/fixtures/stores.json`, 'utf8'));
const tokens = JSON.parse(readFileSync(`${root}/../../docs/brand/tokens/tokens.json`, 'utf8')).color;
const { branding } = stores['demo-trading'];
const files = (dir) => readdirSync(dir).flatMap((name) => {
  const path = `${dir}/${name}`;
  if (name === 'node_modules') return [];
  return statSync(path).isDirectory() ? files(path) : [path];
});
const shipped = files(root).filter((f) => /\.(mjs|css|json)$/.test(f) && !f.endsWith('.test.mjs'));
const asset = createAssets(stores);
const text = (path) => asset(path, 'demo-trading').body.toString();

test('the styles use tokens only, follow the reading direction and name no unknown variable', () => {
  for (const f of shipped.filter((name) => /\.(mjs|css)$/.test(name))) assert.deepEqual(scanTokens(readFileSync(f, 'utf8'), f), []);
  const css = text('/assets/store.css');
  assert.deepEqual(scanDirection(css), []);
  assert.deepEqual(scanCss(css, definedIn(text('/assets/tokens.css') + text('/assets/tokens.proposed.css'))), []);
});

test('no shipped file names the engine, and the pages hold no text of their own', () => {
  for (const f of shipped) assert.doesNotMatch(readFileSync(f, 'utf8'), /frappe|erpnext|hrms|webshop/i, f);
  const views = readFileSync(`${root}/src/views.mjs`, 'utf8');
  assert.doesNotMatch(views, /[\u0600-\u06FF]/);
  assert.doesNotMatch(views, />[^<>${}`]*[A-Za-z]{2,}[^<>${}`]*</);
});

test('the page texts have the same keys in both languages, none empty, Arabic in Arabic', () => {
  const load = (lang) => JSON.parse(readFileSync(`${root}/messages/${lang}.json`, 'utf8')).pages;
  const leaves = (o, pre = '') => Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' ? leaves(v, `${pre}${k}.`) : [[`${pre}${k}`, v]]));
  const [ar, en] = [leaves(load('ar')), leaves(load('en'))];
  assert.deepEqual(ar.map(([k]) => k), en.map(([k]) => k));
  for (const [k, v] of ar) assert.match(v, /[\u0600-\u06FF]/, k);
  for (const [k, v] of en) assert.match(v, /^[^\u0600-\u06FF]*[A-Za-z][^\u0600-\u06FF]*$/, k);
});

test('tokens and fonts come from the brand\'s own files, and only listed files are served', () => {
  assert.equal(text('/assets/tokens.css'), readFileSync(`${root}/../../docs/brand/tokens/tokens.css`, 'utf8'));
  for (const [, url] of text('/fonts/fonts.css').matchAll(/url\("([^"]+)"\)/g)) assert.equal(asset(url, null).type, 'font/woff2', url);
  for (const path of ['/assets/', '/assets/../package.json', '/fonts/Cairo-OFL.txt', '/__proto__', 'constructor', '/assets/STORE.css']) assert.equal(asset(path, null), null, path);
});

test('no served style names the engine or loads anything from another place', () => {
  for (const path of STYLES) {
    assert.doesNotMatch(text(path), /frappe|erpnext|hrms|webshop/i, path);
    assert.doesNotMatch(text(path).replace(/\/\*[\s\S]*?\*\//g, ''), /https?:|@import|url\((?!"\/fonts\/)/, path);
  }
});

test('a store sets the brandable colours and nothing else, in both themes', () => {
  const css = themeCss('demo-trading', branding);
  assert.match(css, /^:root\[data-tenant="demo-trading"\] \{/);
  assert.match(css, /prefers-color-scheme: dark/);
  assert.ok(css.includes(`--color-primary: ${branding.light['--color-primary']};`) && css.includes(`--color-primary: ${branding.dark['--color-primary']};`));
  assert.equal(text('/assets/theme.css'), css);
  assert.ok(asset('/assets/theme.css', 'demo-gifts').body.includes(stores['demo-gifts'].branding.light['--color-primary']));
  assert.equal(asset('/assets/theme.css', undefined).body, '');
  assert.equal(themeCss('plain', undefined), ''); // no colours of its own: the platform's look
  const broken = (mode, name, value) => ({ ...branding, [mode]: { ...branding[mode], [name]: value } });
  for (const wrong of [
    broken('light', '--color-danger', '#000000'), broken('dark', '--seshna-mark', '#000000'), broken('light', '--color-primary', 'red;} body{display:none'),
    { ...branding, light: { '--color-primary': '#006E67' } }, { ...branding, dark: undefined }, { ...branding, light: null },
  ]) assert.equal(themeCss('demo-trading', wrong), '');
  assert.equal(themeCss('x"] body{', branding), '');
});

test('the colours of the made-up stores can be read, in both themes', () => {
  for (const [slug, { branding: b }] of Object.entries(stores)) {
    for (const mode of ['light', 'dark']) {
      const c = b[mode];
      for (const fill of ['--color-primary', '--color-primary-hover', '--color-primary-pressed']) assert.ok(ratio(c['--color-primary-label'], c[fill]) >= 4.5, `${slug} ${mode} ${fill}`);
      for (const under of ['background', 'surface']) assert.ok(ratio(c['--color-primary'], tokens[mode][under].hex) >= 4.5, `${slug} ${mode} ${under}`);
    }
  }
});
