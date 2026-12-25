// The files a store page may load, and the store's own colours (ADR-0014). Tokens and fonts are the brand's own files,
// read from where they live; nothing is copied. A path that is not listed here is not served.
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';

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

// What a store may set, from docs/brand/12-tenant-theming.md section 2; only the ones store pages use.
const NEEDED = ['--color-primary', '--color-primary-hover', '--color-primary-pressed', '--color-primary-label'];
const ALLOWED = new Set([...NEEDED, '--color-link-visited', '--state-selected', '--state-secondary-hover', '--state-secondary-pressed']);
const COLOUR = /^(#[0-9A-F]{6}|rgba\((\d{1,3},){3}0\.\d{1,3}\))$/;
const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

const usable = (colours) => Boolean(colours) && typeof colours === 'object' && NEEDED.every((name) => Object.hasOwn(colours, name))
  && Object.entries(colours).every(([name, value]) => ALLOWED.has(name) && COLOUR.test(value));

/**
 * The store's colours as CSS, loaded after the tokens. `branding.light` and `.dark` are what
 * docs/brand/tools/derive_tenant_theme.py makes of the store's one primary colour, contrast checked there.
 * Anything else in them gives '' and with it the platform's look: one store's bad entry never reaches a page
 * and never stops another store.
 */
export function themeCss(slug, branding) {
  if (!SLUG.test(slug) || !usable(branding?.light) || !usable(branding?.dark)) return '';
  const rules = (colours) => Object.entries(colours).map(([name, value]) => `${name}: ${value};`).join(' ');
  const store = `:root[data-tenant="${slug}"]`;
  return `${store} { ${rules(branding.light)} }
@media (prefers-color-scheme: dark) { ${store}:not([data-theme="light"]) { ${rules(branding.dark)} } }
${store}[data-theme="dark"] { ${rules(branding.dark)} }
`;
}

/** Answers (path, slug) with { body, type }, or null for a path that is not served. */
export function createAssets(stores) {
  const files = new Map(Object.entries(FILES).map(([path, [file, type]]) => [path, { body: readFileSync(new URL(file, import.meta.url)), type }]));
  const themes = new Map(Object.entries(stores).map(([slug, store]) => [slug, { body: themeCss(slug, store.branding), type: CSS }]));
  return (path, slug) => (path === '/assets/theme.css' ? themes.get(slug) ?? { body: '', type: CSS } : files.get(path) ?? null);
}
