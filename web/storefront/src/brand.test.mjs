import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { mix, ratio } from '../../scripts/contrast.mjs';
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
  assert.equal(text('/assets/tokens.css'), readFileSync(`${root}/../../docs/brand/tokens/tokens.css`, 'utf8').replace(/\/\*[\s\S]*?\*\//g, ''));
  for (const [, url] of text('/fonts/fonts.css').matchAll(/url\("([^"]+)"\)/g)) assert.equal(asset(url, null).type, 'font/woff2', url);
  for (const path of ['/assets/', '/assets/../package.json', '/fonts/Cairo-OFL.txt', '/__proto__', 'constructor', '/assets/STORE.css']) assert.equal(asset(path, null), null, path);
});

test('no served style names the engine or loads anything from another place', () => {
  for (const path of STYLES) {
    assert.doesNotMatch(text(path), /frappe|erpnext|hrms|webshop/i, path);
    assert.doesNotMatch(text(path), /https?:|@import|url\((?!"\/fonts\/)/, path);
  }
});

test('a served style brings no comment, so no plan or decision number', () => {
  for (const path of STYLES) assert.doesNotMatch(text(path, 'demo-trading'), /\/\*|\b(WEB|BRD|ADR|Q)-\d/, path);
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
    broken('light', '--state-selected', '#006E67'), broken('light', '--state-selected', 'rgba(0,110,103,1.5)'), broken('dark', '--state-secondary-hover', 'rgba(999,110,103,0.08)'),
    broken('light', '--color-primary', 'rgba(0,110,103,0.12)'), broken('light', '--color-primary', `${branding.light['--color-primary']};}body{display:none`),
    broken('dark', '--state-selected', `${branding.dark['--state-selected']};}body{display:none`),
  ]) assert.equal(themeCss('demo-trading', wrong), '');
  assert.equal(themeCss('x"] body{', branding), '');
});

// Black and white themes, and what one unreadable colour does to a store.
const plain = (ink, paper, tint) => Object.fromEntries(Object.keys(branding.light).map((name) => [name, name.startsWith('--state') ? tint : name === '--color-primary-label' ? paper : ink]));
const mono = { light: plain('#000000', '#FFFFFF', 'rgba(0,0,0,0.08)'), dark: plain('#FFFFFF', '#000000', 'rgba(255,255,255,0.08)') };

test('a store colour that cannot be read gives the store the platform\'s look, in either theme', () => {
  assert.notEqual(themeCss('demo-trading', mono), '');
  for (const mode of ['light', 'dark']) {
    const paper = tokens[mode].surface.hex;
    const all = Object.fromEntries(Object.entries(mono[mode]).map(([name, value]) => [name, name.startsWith('--state') ? value : paper]));
    assert.equal(themeCss('demo-trading', { ...mono, [mode]: all }), '', `${mode}: the colour of the page on the page`);
    const label = mono[mode]['--color-primary-label'];
    for (const name of ['--color-primary', '--color-primary-hover', '--color-primary-pressed', '--color-link-visited']) {
      assert.equal(themeCss('demo-trading', { ...mono, [mode]: { ...mono[mode], [name]: label } }), '', `${mode} ${name}`);
    }
    // Ink on a tint so strong that the words on it are gone.
    const strong = mode === 'light' ? 'rgba(0,0,0,0.9)' : 'rgba(255,255,255,0.9)';
    for (const name of ['--state-selected', '--state-secondary-hover', '--state-secondary-pressed']) {
      assert.equal(themeCss('demo-trading', { ...mono, [mode]: { ...mono[mode], [name]: strong } }), '', `${mode} ${name}`);
    }
  }
  // A button that can be read but not seen on the page, and a tint that only the store's own ink is dark enough for.
  assert.equal(themeCss('demo-trading', { ...mono, light: { ...mono.light, '--color-primary-label': '#757575', '--color-primary-hover': '#FFFFFF' } }), '');
  assert.notEqual(themeCss('demo-trading', { ...mono, light: { ...mono.light, '--color-primary-label': '#757575' } }), '');
  assert.equal(themeCss('demo-trading', { ...mono, light: { ...mono.light, '--state-selected': 'rgba(119,119,119,0.999)' } }), '');
  for (const name of ['--color-primary-hover', '--color-primary-pressed']) { // seen on the page, but its words cannot be read
    assert.equal(themeCss('demo-trading', { ...mono, light: { ...mono.light, [name]: '#8A8A8A' } }), '', name);
  }
  // The line itself: 4.5 to 1 passes on both papers, just under it does not.
  const grey = (n) => `#${n.toString(16).padStart(2, '0').repeat(3).toUpperCase()}`;
  for (const [mode, white, step] of [['light', 255, 1], ['dark', 0, -1]]) {
    const tint = `rgba(${white},${white},${white},0.01)`;
    const under = ['background', 'surface'].map((name) => tokens[mode][name].hex).flatMap((paper) => [paper, mix(grey(white), 0.01, paper)]);
    const readable = [...Array(256).keys()].filter((n) => under.every((paper) => ratio(grey(n), paper) >= 4.5));
    const edge = mode === 'light' ? readable.at(-1) : readable[0];
    const theme = (n) => ({ ...mono, [mode]: { ...mono[mode], '--color-primary': grey(n), '--state-selected': tint, '--state-secondary-hover': tint, '--state-secondary-pressed': tint } });
    assert.notEqual(themeCss('demo-trading', theme(edge)), '', mode);
    assert.equal(themeCss('demo-trading', theme(edge + step)), '', mode);
  }
});

test('the made-up stores have colours of their own that can be read', () => {
  for (const [slug, store] of Object.entries(stores)) assert.notEqual(themeCss(slug, store.branding), '', slug);
});
