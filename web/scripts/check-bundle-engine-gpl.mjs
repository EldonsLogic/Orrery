// ADR-0074 rule 2 (QA-026): no engine code and no GPL or AGPL licence in a shipped bundle.
// Scans built output (web static exports, and mobile or desktop bundles when they exist), and the source trees
// of the packages shipped without a build (public pages, storefront), for
// - a file or folder name containing frappe, erpnext, hrms or webshop;
// - those names inside file contents (package names, paths, source maps);
// - GPL or AGPL licence identifiers or licence text (LGPL is not matched; it needs its own review).
// It also checks the package names in pnpm-lock.yaml, since minifying can drop a package's name from a bundle.
// Usage: node scripts/check-bundle-engine-gpl.mjs [bundleDir ...]
// With no arguments it fails if a required bundle dir is missing; mobile and desktop are scanned once they exist.
// No mobile or desktop app exists yet, so with no arguments it also fails if one appears anywhere in the repo
// (ADR-0074 decision 3c, ADR-0136). Whoever adds one builds its bundle in CI, scans it here and replaces that assertion.
// In a source-shipped package, test files and node_modules are not the bundle, and declared npm dependencies
// fail the check because nothing here scans them.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ENGINE = /(?<![a-z0-9])(?:frappe|erpnext|hrms|webshop)(?![a-z0-9])/i;
const GPL_ID = /(?<![a-z0-9])A?GPL-?(?:v?[1-3](?:\.\d)?)?(?:-only|-or-later|\+)?(?![a-z0-9])/i;
const GPL_TEXT = /GNU\s+(?:Affero\s+)?General\s+Public\s+Licen[cs]e/i;
const BINARY = /\.(png|jpe?g|gif|ico|webp|avif|woff2?|ttf|otf|eot|mp4|webm|zip|gz|pdf|wasm)$/i;
const MAX_BYTES = 20 * 1024 * 1024;

const SOURCE_DIRS = ['public', 'storefront'];
export const REQUIRED_DIRS = ['app/out', 'marketing/out', ...SOURCE_DIRS];
const OPTIONAL_DIRS = ['../mobile/dist', '../desktop/dist'];

const APP_FILE = /^(capacitor\.config\.(ts|js|json)|tauri\.conf\.json5?|pubspec\.yaml|AndroidManifest\.xml|electron-builder\.(ya?ml|json5?)|forge\.config\.(ts|js|cjs|mjs)|.*\.xcodeproj)$/;
const APP_DEP = /^(react-native|expo|electron(-builder)?|cordova(-.*)?|nativescript|@nativescript\/.*|@capacitor(-community)?\/.*|@tauri-apps\/.*)$/;
const NOT_OURS = /^(node_modules|\.git|\.claude|\.next|\.venv)$/;
const DEP_FIELDS = ['dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies'];

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

// null unless the manifest and each of its dependency fields are JSON objects, so callers report it by name.
function readPackage(file) {
  try {
    const pkg = JSON.parse(readFileSync(file, 'utf8'));
    return isObject(pkg) && DEP_FIELDS.every((k) => pkg[k] === undefined || isObject(pkg[k])) ? pkg : null;
  } catch {
    return null;
  }
}

const unreadable = (file) => ({ file, rule: 'unreadable-package', msg: 'cannot be read as a package.json object, so its dependencies cannot be checked' });

export function findApps(root, dir = root) {
  const out = [];
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch (err) {
    const file = relative(root, dir).replaceAll('\\', '/') || '.';
    return [{ file, rule: 'unreadable-folder', msg: `folder cannot be read (${err.code}), so it cannot be checked for apps` }];
  }
  for (const e of entries) {
    if (NOT_OURS.test(e.name)) continue;
    const p = join(dir, e.name);
    let marker = APP_FILE.test(e.name) ? e.name : undefined;
    if (e.name === 'package.json') {
      const pkg = readPackage(p);
      if (!pkg) {
        out.push(unreadable(relative(root, p).replaceAll('\\', '/')));
        continue;
      }
      marker = DEP_FIELDS.flatMap((k) => Object.keys(pkg[k] ?? {})).find((n) => APP_DEP.test(n));
    }
    if (marker) {
      out.push({ file: relative(root, p).replaceAll('\\', '/'), rule: 'unscanned-app', msg: `mobile or desktop app (${marker}) whose bundle is not scanned; scan its bundle in the web job and replace this assertion in the same PR (ADR-0136)` });
    } else if (e.isDirectory()) out.push(...findApps(root, p));
  }
  return out;
}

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

function* walk(dir, skip) {
  for (const name of readdirSync(dir)) {
    if (skip?.test(name)) continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p, skip);
    else yield p;
  }
}

const NOT_SHIPPED = /^node_modules$|\.test\.mjs$/;

function scanDependencies(dir) {
  const file = join(dir, 'package.json');
  if (!existsSync(file)) return [];
  const pkg = readPackage(file);
  if (!pkg) return [unreadable('package.json')];
  const names = ['dependencies', 'optionalDependencies', 'peerDependencies'].flatMap((k) => Object.keys(pkg[k] ?? {}));
  return names.length
    ? [{ file: 'package.json', rule: 'unscanned-dependency', msg: `npm dependencies are not scanned here: ${names.join(', ')}` }]
    : [];
}

// Integrity hashes are dropped: random base64 can spell an engine name.
export function scanLockfile(text) {
  return scanText(text.replace(/integrity: [^,}\n]+/g, ''), 'pnpm-lock.yaml').filter((h) => h.rule === 'engine-name');
}

export function scanDir(dir, { source = false } = {}) {
  const out = source ? scanDependencies(dir) : [];
  for (const p of walk(dir, source ? NOT_SHIPPED : undefined)) {
    const rel = relative(dir, p).replaceAll('\\', '/');
    out.push(...scanName(rel));
    if (BINARY.test(p)) continue;
    if (statSync(p).size > MAX_BYTES) {
      out.push({ file: rel, rule: 'unscanned-file', msg: 'file too large to scan' });
      continue;
    }
    out.push(...scanText(readFileSync(p, 'utf8'), rel));
  }
  return out;
}

export function main(argv, cwd = resolve(dirname(fileURLToPath(import.meta.url)), '..')) {
  const required = (argv.length ? argv : REQUIRED_DIRS).map((d) => resolve(cwd, d));
  const missing = required.filter((d) => !existsSync(d));
  if (missing.length) {
    console.error(`check-bundle-engine-gpl: missing bundle directory ${missing.join(', ')}; build first (pnpm build)`);
    return 1;
  }
  const optional = argv.length ? [] : OPTIONAL_DIRS.map((d) => resolve(cwd, d)).filter((d) => existsSync(d));
  const sources = SOURCE_DIRS.map((d) => resolve(cwd, d));
  const dirs = [...required, ...optional];
  let bad = 0;
  if (!argv.length) {
    const lock = resolve(cwd, 'pnpm-lock.yaml');
    if (!existsSync(lock)) {
      console.error(`check-bundle-engine-gpl: missing ${lock}`);
      return 1;
    }
    const hits = scanLockfile(readFileSync(lock, 'utf8'));
    for (const h of hits) console.error(`${lock}:${h.line} [${h.rule}] engine package in the lockfile`);
    bad += hits.length;
    console.log(`checked ${lock}: ${hits.length} violation(s)`);
    const apps = findApps(resolve(cwd, '..'));
    for (const h of apps) console.error(`${h.file} [${h.rule}] ${h.msg}`);
    bad += apps.length;
    console.log(`checked for mobile and desktop apps: ${apps.length} violation(s)`);
  }
  for (const d of dirs) {
    const hits = scanDir(d, { source: sources.includes(d) });
    for (const h of hits) console.error(`${d}: ${h.file}${h.line ? `:${h.line}` : ''} [${h.rule}] ${h.msg}`);
    bad += hits.length;
    console.log(`checked ${d}: ${hits.length} violation(s)`);
  }
  return bad ? 1 : 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) process.exit(main(process.argv.slice(2)));
