// QA-014: the ways the browser pass must not be green. One test for each.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { exitCode, languageFindings, missingPages, notCheckedFindings, screenFindings, staleEntries, summary } from './a11y-browser/verdict.mjs';

const good = { main: true, text: 40, screen: null, thrown: [] };

test('a page with a main area and text is not a finding', () => assert.deepEqual(screenFindings(good), []));
test('an empty page is a finding', () => {
  assert.match(screenFindings({ ...good, text: 0 })[0], /empty page/);
  assert.match(screenFindings({ ...good, main: false })[0], /empty page: there is no main/);
});
test('a page that threw, or shows the error screen, is a finding', () => {
  assert.match(screenFindings({ ...good, thrown: ['TypeError: x is undefined'] })[0], /crashed: TypeError/);
  assert.match(screenFindings({ ...good, screen: 'error' })[0], /^error screen:/);
});
test('a "not found" page is a finding, except where it is the page asked for', () => {
  assert.match(screenFindings({ ...good, screen: 'not-found' })[0], /not found/);
  assert.deepEqual(screenFindings({ ...good, screen: 'not-found' }, { expectNotFound: true }), []);
});
test('a site without pages, and a route without pages, stop the pass and are named', () => {
  assert.throws(() => missingPages('marketing', [], []), /marketing has no pages/);
  assert.throws(() => missingPages('app', ['/home/'], ['/payroll/runs/[id]']), /no exported page for \/payroll\/runs\/\[id\]/);
  missingPages('app', ['/home/'], []);
});
test('a listed finding that is gone is red', () => {
  const open = [{ address: /^app en \/x\/$/, finding: /cut off/ }];
  assert.match(staleEntries(open, 'app en /x/', [])[0], /no longer found/);
  assert.deepEqual(staleEntries(open, 'app en /x/', ['[320px] reflow: cut off: a']), []);
  assert.deepEqual(staleEntries(open, 'app en /y/', []), []);
});
test('a page in another language or direction than asked for is a finding', () => {
  assert.deepEqual(languageFindings({ lang: 'ar', dir: 'rtl' }, 'ar'), []);
  assert.match(languageFindings({ lang: 'ar', dir: 'ltr' }, 'ar')[0], /language/);
  assert.match(languageFindings({ lang: '', dir: '' }, 'en')[0], /language/);
});
test('a page that is loading, signed out, or sent elsewhere is a finding', () => {
  assert.match(screenFindings({ ...good, screen: 'loading' })[0], /^loading:/);
  assert.match(screenFindings({ ...good, screen: 'signed-out' })[0], /^signed out:/);
  assert.match(screenFindings({ ...good, path: '/demo/' }, { expectPath: '/practice/' })[0], /^redirected: asked for \/practice\//);
  assert.deepEqual(screenFindings({ ...good, path: '/practice/' }, { expectPath: '/practice/' }), []);
});
test('a page that does not show what its address asks for is a finding', () => {
  assert.match(screenFindings({ ...good, shows: false }, { shows: 'form input' })[0], /^other content: .*form input/);
  assert.deepEqual(screenFindings({ ...good, shows: true }, { shows: 'form input' }), []);
});
test('a page listed as not checked must still just show its error screen', () => {
  assert.deepEqual(notCheckedFindings(screenFindings({ ...good, screen: 'error' })), []);
  assert.match(notCheckedFindings([])[0], /shows content.*remove the entry/);
  assert.match(notCheckedFindings(screenFindings({ ...good, screen: 'not-found' }))[0], /remove the entry/);
  assert.match(notCheckedFindings(screenFindings({ ...good, screen: 'error', thrown: ['TypeError'] }))[0], /remove the entry/);
});
test('the run is red on a finding, on a page that did not show its content, and when nothing was looked at', () => {
  const sound = { failures: 0, unshown: 0, pages: 3, skipped: 0 };
  assert.equal(exitCode(sound), 0);
  assert.equal(exitCode({ ...sound, pages: 0, skipped: 1 }), 0);
  assert.equal(exitCode({ ...sound, failures: 1 }), 1);
  assert.equal(exitCode({ ...sound, unshown: 1 }), 1);
  assert.equal(exitCode({ ...sound, pages: 0 }), 1);
});
test('the summary gives each count in its own place, so a page that was not seen is never among the checked ones', () => {
  const lines = summary({ pages: 1, failures: 2, known: 3, skipped: 4, unshown: 5, unsure: 6 }).split('\n');
  assert.deepEqual(lines.map((line) => line.match(/\d+/g).map(Number)), [[1, 2, 3], [4, 5], [6]]);
  assert.match(lines[0], /^1 pages showed their content and were checked, 2 findings, 3 lines listed as open/);
  assert.match(lines[1], /^4 pages listed as NOT checked, 5 did not show their content/);
  assert.match(lines[2], /could not decide 6 elements/);
});
