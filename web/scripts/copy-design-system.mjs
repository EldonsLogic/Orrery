// WEB-019: host the generated design-system preview pages (docs/brand/preview*.html) with the app.
// Runs after `next build`; copies them into out/design-system/. The app build then runs externalize-inline-scripts.mjs,
// which rewrites the inline scripts in the copies. Never edit the copies or the sources by hand.
import { copyFileSync, existsSync, mkdirSync, readdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
export const SOURCE = resolve(here, '../../docs/brand');
export const PAGES = ['preview.html', 'preview-tenant-themes.html'];

export function copyDesignSystem(outDir = resolve(here, '../app/out')) {
  if (!existsSync(outDir)) throw new Error(`build output not found: ${outDir} (run next build first)`);
  const target = resolve(outDir, 'design-system');
  mkdirSync(target, { recursive: true });
  for (const page of PAGES) copyFileSync(resolve(SOURCE, page), resolve(target, page));
  // index.html so /design-system/ works; it is the main preview page.
  copyFileSync(resolve(SOURCE, 'preview.html'), resolve(target, 'index.html'));
  return readdirSync(target);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) console.log('design-system:', copyDesignSystem().join(', '));
