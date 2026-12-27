// The files a store page may load, and the store's own colours (ADR-0014). Tokens and fonts are the brand's own files,
// read from where they live; nothing is copied. A path that is not listed here is not served.
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';
import { mix, ratio } from '../../scripts/contrast.mjs';

const CSS = 'text/css; charset=utf-8';
const FILES = {
  '/assets/tokens.css': ['../../../docs/brand/tokens/tokens.css', CSS],
  '/assets/tokens.proposed.css': ['../../../docs/brand/tokens/tokens.proposed.css', CSS],
  '/assets/store.css': ['../static/store.css', CSS],
  '/fonts/fonts.css': ['../../app/src/styles/fonts.css', CSS],
  '/fonts/Cairo-subset.woff2': ['../../app/public/fonts/Cairo-subset.woff2', 'font/woff2'],
  '/fonts/ReadexPro-subset.woff2': ['../../app/public/fonts/ReadexPro-subset.woff2', 'font/woff2'],
};
export const STYLES = ['/fonts/fonts.css', '/assets/tokens.css', '/assets/tokens.proposed.css', '/assets/theme.css', '/assets/store.css'];

// What a store sets, from docs/brand/12-tenant-theming.md section 2: exactly these names, in both themes.
const INKS = ['--color-primary', '--color-link-visited'];
const FILLS = ['--color-primary', '--color-primary-hover', '--color-primary-pressed'];
const LABEL = '--color-primary-label';
const TINTS = ['--state-selected', '--state-secondary-hover', '--state-secondary-pressed'];
const HEXES = new Set([...INKS, ...FILLS, LABEL]);
const NAMES = [...HEXES, ...TINTS];
const HEX = /^#[0-9A-F]{6}$/;
const TINT = /^rgba\((\d{1,3}),(\d{1,3}),(\d{1,3}),(0\.\d{1,3})\)$/;
const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

const neutral = JSON.parse(readFileSync(new URL('../../../docs/brand/tokens/tokens.json', import.meta.url), 'utf8')).color;
const TEXT_MIN = 4.5; // WCAG 2.2, 1.4.3
const EDGE_MIN = 3; // 1.4.11: the edge of a button against what is behind it

/** The tint laid over a paper, as #RRGGBB; null when it is not a colour. */
function laid(tint, paper) {
  const [, r, g, b, alpha] = TINT.exec(tint) ?? [];
  const parts = [r, g, b].map(Number);
  if (!parts.every((n) => n <= 255)) return null;
  return mix(`#${parts.map((n) => n.toString(16).padStart(2, '0')).join('')}`, Number(alpha), paper);
}

/** The colours of one theme are taken when they are all there, are plain colours, and everything written in or on them can be read. */
function usable(colours, theme) {
  if (!colours || typeof colours !== 'object') return false;
  if (Object.keys(colours).length !== NAMES.length) return false; // a missing name fails below, so none is there that is not listed
  if (![...HEXES].every((name) => HEX.test(colours[name]))) return false;
  if (!FILLS.every((fill) => ratio(colours[LABEL], colours[fill]) >= TEXT_MIN)) return false;
  return [neutral[theme].background.hex, neutral[theme].surface.hex].every((paper) => {
    const papers = [paper, ...TINTS.map((name) => laid(colours[name], paper))];
    return papers.every((under) => under && ratio(neutral[theme].text.hex, under) >= TEXT_MIN && INKS.every((ink) => ratio(colours[ink], under) >= TEXT_MIN))
      && FILLS.every((fill) => ratio(colours[fill], paper) >= EDGE_MIN);
  });
}

/**
 * The store's colours as CSS, loaded after the tokens. `branding.light` and `.dark` are what
 * docs/brand/tools/derive_tenant_theme.py makes of the store's one primary colour. A name, a value or a contrast that
 * does not hold, in either theme, gives '' and with it the platform's look in both: one store's bad entry never
 * reaches a page and never stops another store.
 */
export function themeCss(slug, branding) {
  if (!SLUG.test(slug) || !usable(branding?.light, 'light') || !usable(branding?.dark, 'dark')) return '';
  const rules = (colours) => Object.entries(colours).map(([name, value]) => `${name}: ${value};`).join(' ');
  const store = `:root[data-tenant="${slug}"]`;
  return `${store} { ${rules(branding.light)} }
@media (prefers-color-scheme: dark) { ${store}:not([data-theme="light"]) { ${rules(branding.dark)} } }
${store}[data-theme="dark"] { ${rules(branding.dark)} }
`;
}

// Our comments name plan rows and decisions, which are nothing for a shopper's browser.
const served = (file, type) => {
  const body = readFileSync(new URL(file, import.meta.url));
  return { body: type === CSS ? body.toString('utf8').replace(/\/\*[\s\S]*?\*\//g, '') : body, type };
};

/** Answers (path, slug) with { body, type }, or null for a path that is not served. */
export function createAssets(stores) {
  const files = new Map(Object.entries(FILES).map(([path, [file, type]]) => [path, served(file, type)]));
  const themes = new Map(Object.entries(stores).map(([slug, store]) => [slug, { body: themeCss(slug, store.branding), type: CSS }]));
  return (path, slug) => (path === '/assets/theme.css' ? themes.get(slug) ?? { body: '', type: CSS } : files.get(path) ?? null);
}
