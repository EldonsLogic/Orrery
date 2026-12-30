import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { openPages } from './check-demo-gate.mjs';

const list = [{ path: 'home', group: 'practice', ready: true }, { path: 'crm', group: 'more', ready: true }, { path: 'demo', group: null, ready: true }, { path: 'later', group: 'more', ready: false }];
const closed = '<main data-demo-gate="loading">Opening the demo</main><script>"id=\\"app-nav\\""</script>';
const open = '<div id="app-nav">menu</div><main>page</main>';

function exported(t, pages) {
  const out = mkdtempSync(join(tmpdir(), 'demo-gate-'));
  t.after(() => rmSync(out, { recursive: true, force: true }));
  for (const [path, html] of Object.entries(pages)) {
    mkdirSync(join(out, path), { recursive: true });
    writeFileSync(join(out, path, 'index.html'), html);
  }
  return out;
}

test('a demo build whose pages ask for the session first passes; the sign-in page needs no session', (t) => {
  const out = exported(t, { home: closed, crm: closed, 'crm/leads': closed, demo: '<form></form>' });
  assert.deepEqual(openPages(out, { demo: true, list }), []);
});
test('a page drawn without the check fails, also one below a listed page, and one that draws the frame beside it', (t) => {
  const out = exported(t, { home: open, crm: closed, 'crm/leads': '<main>page</main>', 'crm/leads/1': closed + open, demo: '' });
  assert.deepEqual(openPages(out, { demo: true, list }).sort(), ['home', 'crm/leads', 'crm/leads/1'].map((p) => `/${p}/index.html: drawn without the check of the session`).sort());
});
test('a page that stands in no list fails too without the check; the way in and the pages without data need none', (t) => {
  const out = exported(t, { home: closed, crm: closed, 'crm/leads': closed, forgotten: open, 'demo/more': '<main>page</main>', '': '', 404: '', 'design-system': '', login: '', 'login/preview': '', preview: open, 'reset-password': '', 'reset-password/confirm': '' });
  assert.deepEqual(openPages(out, { demo: true, list }).sort(), ['demo/more', 'forgotten'].map((p) => `/${p}/index.html: drawn without the check of the session`));
});
test('a listed page that was not built fails', (t) => {
  assert.deepEqual(openPages(exported(t, { home: closed }), { demo: true, list }), ['/crm/: no page was built']);
});
test('any other build is left alone', (t) => {
  assert.deepEqual(openPages(exported(t, { home: open }), { demo: false, list }), []);
});
