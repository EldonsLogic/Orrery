import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync, chmodSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { scanText, scanName, scanDir, findApps, main, REQUIRED_DIRS } from './check-bundle-engine-gpl.mjs';

const rules = (t) => scanText(t).map((x) => x.rule);

test('clean text passes, LGPL and lookalike words are not flagged', () => {
  assert.deepEqual(rules('const a = 1; // MIT licence, see LGPL-2.1 note, "frappes" and "pagpl"'), []);
});
test('engine names are flagged', () => {
  assert.deepEqual(rules('import x from "frappe-react-sdk"'), ['engine-name']);
  assert.deepEqual(rules('fetch("/api/method/erpnext.x")'), ['engine-name']);
  assert.deepEqual(rules('/node_modules/hrms/a.js'), ['engine-name']);
  assert.deepEqual(rules('webshop'), ['engine-name']);
  assert.equal(scanName('static/chunks/frappe-ui.js').length, 1);
  assert.equal(scanName('static/chunks/app.js').length, 0);
});
test('GPL and AGPL identifiers and text are flagged', () => {
  assert.deepEqual(rules('SPDX-License-Identifier: GPL-3.0-or-later'), ['gpl-licence']);
  assert.deepEqual(rules('license: AGPL-3.0'), ['gpl-licence']);
  assert.deepEqual(rules('GNU General Public License v3'), ['gpl-licence']);
  assert.deepEqual(rules('GNU Affero General Public License'), ['gpl-licence']);
});
test('planted violation in a bundle dir fails, clean dir passes (ADR-0074 decision 3a)', () => {
  const root = mkdtempSync(join(tmpdir(), 'bundle-'));
  try {
    const clean = join(root, 'clean');
    mkdirSync(join(clean, '_next'), { recursive: true });
    writeFileSync(join(clean, 'index.html'), '<html>Seshna</html>');
    writeFileSync(join(clean, '_next', 'a.js'), 'console.log("hi")');
    assert.deepEqual(scanDir(clean), []);
    assert.equal(main([clean]), 0);

    const planted = join(root, 'planted');
    mkdirSync(join(planted, '_next', 'frappe'), { recursive: true });
    writeFileSync(join(planted, '_next', 'frappe', 'x.js'), '/* GPL-3.0 */');
    writeFileSync(join(planted, 'index.html'), '<html>ok</html>');
    assert.ok(scanDir(planted).length >= 2);
    assert.equal(main([planted]), 1);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
test('no bundle directory at all fails closed', () => {
  assert.equal(main([join(tmpdir(), 'does-not-exist-bundle-xyz')]), 1);
});

const web = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function tree(files) {
  const root = mkdtempSync(join(tmpdir(), 'bundle-'));
  for (const [rel, text] of Object.entries(files)) {
    mkdirSync(dirname(join(root, rel)), { recursive: true });
    writeFileSync(join(root, rel), text);
  }
  return root;
}
const built = { 'app/out/index.html': 'ok', 'marketing/out/index.html': 'ok', 'pnpm-lock.yaml': "lockfileVersion: '9.0'\n" };
const sources = {
  'public/package.json': '{"name":"p"}', 'public/src/handler.mjs': 'export {};', 'public/messages/en.json': '{}',
  'storefront/package.json': '{"name":"s"}', 'storefront/src/service.mjs': 'export {};',
};
// The files are the web workspace; a key starting with ../ sits elsewhere in the repo.
const run = (files) => {
  const root = tree(Object.fromEntries(Object.entries(files).map(([rel, text]) => [join('web', rel), text])));
  try { return main([], join(root, 'web')); } finally { rmSync(root, { recursive: true, force: true }); }
};

const appRules = (files) => {
  const root = tree(Object.fromEntries(Object.entries(files).map(([rel, text]) => [join('web', rel), text])));
  try { return findApps(root).map((h) => h.rule); } finally { rmSync(root, { recursive: true, force: true }); }
};

test('public pages and storefront are required bundles, next to the two static exports', () => {
  assert.deepEqual(REQUIRED_DIRS, ['app/out', 'marketing/out', 'public', 'storefront']);
  assert.equal(run({ ...built, ...sources }), 0);
});
test('planted violation in public pages or storefront source fails (ADR-0074 decision 3a)', () => {
  for (const [rel, text] of [
    ['public/src/handler.mjs', "import 'frappe-client';"],
    ['public/messages/en.json', '{"a":"erpnext"}'],
    ['public/static/public.css', '/* SPDX-License-Identifier: GPL-3.0 */'],
    ['storefront/src/service.mjs', '// GNU Affero General Public License'],
    ['storefront/fixtures/webshop.json', '{}'],
  ]) assert.equal(run({ ...built, ...sources, [rel]: text }), 1, rel);
});
test('test files and installed node_modules of a source-shipped package are not the bundle', () => {
  assert.equal(run({ ...built, ...sources, 'public/src/hygiene.test.mjs': '/frappe|erpnext/', 'storefront/node_modules/x/a.js': 'frappe' }), 0);
});
test('a .test.mjs or node_modules path inside a built export is still scanned', () => {
  assert.equal(run({ ...built, ...sources, 'app/out/a.test.mjs': 'frappe' }), 1);
  assert.equal(run({ ...built, ...sources, 'app/out/node_modules/a.js': 'frappe' }), 1);
});
test('a source-shipped package with npm dependencies fails, since their licences are not scanned', () => {
  for (const key of ['dependencies', 'optionalDependencies', 'peerDependencies']) {
    assert.equal(run({ ...built, ...sources, 'public/package.json': JSON.stringify({ [key]: { leftpad: '1' } }) }), 1, key);
  }
  assert.equal(run({ ...built, ...sources, 'storefront/package.json': '{"devDependencies":{"leftpad":"1"}}' }), 0);
});
test('one missing required bundle fails even when the others exist', () => {
  for (const missing of ['app/out/index.html', 'marketing/out/index.html']) {
    const files = { ...built, ...sources };
    delete files[missing];
    assert.equal(run(files), 1, missing);
  }
  assert.equal(run(built), 1);
});
test('the real public pages and storefront trees are clean', () => {
  assert.equal(main(['public', 'storefront'], web), 0);
});
test('an engine package in the lockfile fails even when minifying drops its name from the output', () => {
  for (const name of ['frappe-gantt@1.0.0', "'@frappe/ui@1.0.0'", 'erpnext@15.0.0']) {
    assert.equal(run({ ...built, ...sources, 'pnpm-lock.yaml': `packages:\n  ${name}:\n` }), 1, name);
  }
  assert.equal(run({ ...built, ...sources, 'pnpm-lock.yaml': '    resolution: {integrity: sha512-ab+hrms/cd==}\n' }), 0);
});
test('a missing lockfile fails closed', () => {
  const files = { ...built, ...sources };
  delete files['pnpm-lock.yaml'];
  assert.equal(run(files), 1);
});
test('a text file too large to scan fails instead of being skipped', () => {
  assert.equal(run({ ...built, ...sources, 'app/out/big.js': 'a'.repeat(20 * 1024 * 1024 + 1) }), 1);
});
test('a mobile or desktop app anywhere in the repo fails until its bundle is scanned (ADR-0074 decision 3c)', () => {
  for (const [rel, text] of [
    ['../apps/mobile/package.json', '{"dependencies":{"react-native":"1"}}'],
    ['../apps/mobile/package.json', '{"devDependencies":{"expo":"1"}}'],
    ['../apps/desktop/package.json', '{"devDependencies":{"electron":"1"}}'],
    ['../apps/mobile/package.json', '{"peerDependencies":{"react-native":"1"}}'],
    ['../apps/desktop/package.json', '{"optionalDependencies":{"@tauri-apps/api":"1"}}'],
    ['../mobile/pubspec.yaml', 'name: x'],
    ['../desktop/src-tauri/tauri.conf.json', '{}'],
    ['app/capacitor.config.ts', ''],
    ['../mobile/ios/App.xcodeproj/project.pbxproj', ''],
    ['../apps/mobile/package.json', '{"dependencies":{"@capacitor/core":"1"}}'],
    ['../apps/mobile/package.json', '{"dependencies":{"@capacitor-community/sqlite":"1"}}'],
    ['../apps/mobile/package.json', '{"dependencies":{"cordova-plugin-camera":"1"}}'],
    ['../apps/mobile/package.json', '{"dependencies":{"nativescript":"1"}}'],
    ['../apps/desktop/package.json', '{"devDependencies":{"electron-builder":"1"}}'],
    ['../desktop/forge.config.js', ''],
  ]) {
    assert.deepEqual(appRules({ [rel]: text }), ['unscanned-app'], rel);
    assert.equal(run({ ...built, ...sources, [rel]: text }), 1, rel);
  }
});
test('dist and out folders are searched too, next to a package.json or not', () => {
  for (const rel of ['../tools/dist/mobile/pubspec.yaml', '../mobile/dist/ios/App.xcodeproj/project.pbxproj', '../mobile/out/android/app/src/main/AndroidManifest.xml']) {
    assert.deepEqual(appRules({ '../mobile/package.json': '{}', '../tools/package.json': '{}', [rel]: '' }), ['unscanned-app'], rel);
  }
});
test('a package.json that cannot be read is a named violation, not a crash', () => {
  const bad = ['{ // comment\n}', 'null', '[{"expo":"1"}]', '{"dependencies":"expo"}', '{"devDependencies":["expo"]}', '{"peerDependencies":null}'];
  for (const rel of ['../tools/x/package.json', 'public/package.json']) {
    for (const text of bad) assert.equal(run({ ...built, ...sources, [rel]: text }), 1, `${rel} ${text}`);
  }
  for (const text of bad) assert.deepEqual(appRules({ '../tools/x/package.json': text }), ['unreadable-package'], text);
});
test('a folder that cannot be read is a named violation, not a crash', { skip: process.platform === 'win32' || process.getuid() === 0 }, () => {
  const root = tree({ 'locked/a.txt': '' });
  try {
    chmodSync(join(root, 'locked'), 0o000);
    assert.deepEqual(findApps(root).map((h) => [h.file, h.rule]), [['locked', 'unreadable-folder']]);
  } finally {
    chmodSync(join(root, 'locked'), 0o700);
    rmSync(root, { recursive: true, force: true });
  }
});
test('installed packages and ordinary web packages are not mobile or desktop apps', () => {
  assert.equal(run({
    ...built, ...sources,
    'app/package.json': '{"dependencies":{"react":"1","react-dom":"1"}}',
    'node_modules/electron/package.json': '{"dependencies":{"electron":"1"}}',
    '../.claude/worktrees/x/pubspec.yaml': '',
  }), 0);
});
