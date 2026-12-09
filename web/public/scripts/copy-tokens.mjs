// Copies the generated brand tokens into static/ at build time. Never hand-edit the copies.
import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const from = resolve(here, '../../../docs/brand/tokens');
const to = resolve(here, '../static');
mkdirSync(to, { recursive: true });
for (const f of ['tokens.css', 'tokens.proposed.css']) copyFileSync(resolve(from, f), resolve(to, f));
