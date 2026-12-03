import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanText, scanName, scanDir, main } from './check-bundle-engine-gpl.mjs';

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
