// ADR-0074 rule 2 (QA-026): no engine code and no GPL or AGPL licence in a shipped bundle.
// Scans built output (web static exports, and mobile or desktop bundles when they exist) for
// - a file or folder name containing frappe, erpnext, hrms or webshop;
// - those names inside file contents (package names, paths, source maps);
// - GPL or AGPL licence identifiers or licence text (LGPL is not matched; it needs its own review).
// Usage: node scripts/check-bundle-engine-gpl.mjs [bundleDir ...]
// With no arguments it scans the default bundle dirs that exist and fails if none exists.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ENGINE = /(?<![a-z0-9])(?:frappe|erpnext|hrms|webshop)(?![a-z0-9])/i;
const GPL_ID = /(?<![a-z0-9])A?GPL-?(?:v?[1-3](?:\.\d)?)?(?:-only|-or-later|\+)?(?![a-z0-9])/i;
const GPL_TEXT = /GNU\s+(?:Affero\s+)?General\s+Public\s+Licen[cs]e/i;
const BINARY = /\.(png|jpe?g|gif|ico|webp|avif|woff2?|ttf|otf|eot|mp4|webm|zip|gz|pdf|wasm)$/i;
const MAX_BYTES = 20 * 1024 * 1024;

export const DEFAULT_DIRS = ['app/out', 'marketing/out', '../mobile/dist', '../desktop/dist'];

export function scanName(rel) {
  return ENGINE.test(rel) ? [{ file: rel, rule: 'engine-name', msg: 'engine package or file name in a shipped bundle' }] : [];
}

export function scanText(text, file = '<memory>') {
  const out = [];
  text.split('\n').forEach((line, i) => {
    if (ENGINE.test(line)) out.push({ file, line: i + 1, rule: 'engine-name', msg: 'engine name inside a shipped bundle' });
    if (GPL_ID.test(line) || GPL_TEXT.test(line)) out.push({ file, line: i + 1, rule: 'gpl-licence', msg: 'GPL or AGPL licence in a shipped bundle' });
  });
  return out;
}

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p);
    else yield p;
  }
}

export function scanDir(dir) {
  const out = [];
  for (const p of walk(dir)) {
    const rel = relative(dir, p).replaceAll('\\', '/');
    out.push(...scanName(rel));
    if (BINARY.test(p) || statSync(p).size > MAX_BYTES) continue;
    out.push(...scanText(readFileSync(p, 'utf8'), rel));
  }
  return out;
}

export function main(argv, cwd = resolve(dirname(fileURLToPath(import.meta.url)), '..')) {
  const dirs = (argv.length ? argv : DEFAULT_DIRS).map((d) => resolve(cwd, d)).filter((d) => existsSync(d));
  if (!dirs.length) {
    console.error('check-bundle-engine-gpl: no bundle directory found; build first (pnpm build)');
    return 1;
  }
  let bad = 0;
  for (const d of dirs) {
    const hits = scanDir(d);
    for (const h of hits) console.error(`${d}: ${h.file}${h.line ? `:${h.line}` : ''} [${h.rule}] ${h.msg}`);
    bad += hits.length;
    console.log(`checked ${d}: ${hits.length} violation(s)`);
  }
  return bad ? 1 : 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) process.exit(main(process.argv.slice(2)));
