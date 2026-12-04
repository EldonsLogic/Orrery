// Copies the generated brand tokens into each app at build time. Never hand-edit the copies.
import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { writeBrandingColours } from './gen-branding-colours.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const tokens = resolve(here, '../../docs/brand/tokens');
// tokens.css first, then the accepted v1.1 layer (Q-70), which the apps load after it.
const sources = [
  ['tokens.css', 'tokens.generated.css'],
  ['tokens.proposed.css', 'tokens.proposed.generated.css'],
];

for (const app of ['app', 'marketing']) {
  for (const [from, to] of sources) {
    const target = resolve(here, '..', app, 'src/styles', to);
    mkdirSync(dirname(target), { recursive: true });
    copyFileSync(resolve(tokens, from), target);
  }
}

// Brand icons (generated in docs/brand/logo by docs/brand/tools, never redrawn here) are served from /icons/ in each app.
const logo = resolve(here, '../../docs/brand/logo');
const ICONS = {
  'app-icon.svg': 'app-icon.svg',
  'favicon.svg': 'mark-small.svg',
  'favicon.ico': 'png/favicon.ico',
  'apple-touch-icon.png': 'png/apple-touch-icon.png',
  'icon-192.png': 'png/app-icon-192.png',
  'icon-512.png': 'png/app-icon-512.png',
  'maskable-512.png': 'png/maskable-512.png',
};
for (const app of ['app', 'marketing']) {
  const dir = resolve(here, '..', app, 'public/icons');
  mkdirSync(dir, { recursive: true });
  for (const [target, src] of Object.entries(ICONS)) copyFileSync(resolve(logo, src), resolve(dir, target));
}

// Self-hosted brand fonts (WEB-028, WEB-036): the Studio's subset WOFF2 files and fonts.css are served by marketing too,
// so no page asks Google Fonts or a CDN for a font. Sources stay in web/app; the copies are git-ignored.
const fontsSrc = resolve(here, '../app/public/fonts');
const fontsDir = resolve(here, '../marketing/public/fonts');
mkdirSync(fontsDir, { recursive: true });
for (const f of ['Cairo-subset.woff2', 'Cairo-OFL.txt', 'ReadexPro-subset.woff2', 'ReadexPro-OFL.txt']) copyFileSync(resolve(fontsSrc, f), resolve(fontsDir, f));
// fonts.css goes to public/ (not src/), so the token checker never scans its literal font-family descriptors; the page links it.
copyFileSync(resolve(here, '../app/src/styles/fonts.css'), resolve(fontsDir, 'fonts.css'));

// Branding preview colour data (WEB-007), generated from the same tokens.
writeBrandingColours();
