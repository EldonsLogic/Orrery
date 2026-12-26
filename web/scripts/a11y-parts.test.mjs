// QA-014: the browser pass is split into parts that run at the same time: nothing is left out, and a red part is red.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { part, runParts } from './a11y-browser/parts.mjs';

test('every visit is in exactly one part', () => {
  const visits = Array.from({ length: 203 }, (_, i) => i);
  const together = [1, 2, 3, 4].flatMap((k) => part(visits, k, 4));
  assert.deepEqual(together.sort((a, b) => a - b), visits);
});

test('one red part makes the whole run red, and what it printed (the page) is shown', async () => {
  const printed = [];
  const script = 'const k = process.argv.at(-1); if (k === "2/3") { console.log("app en /broken/"); process.exit(1); }';
  const code = await runParts(3, ['-e', script, '--'], (text) => printed.push(text));
  assert.equal(code, 1);
  assert.match(printed.join(''), /\[2\/3\] app en \/broken\/\n/);
  assert.match(printed.join(''), /\[2\/3\] FAILED/);
  assert.equal(await runParts(2, ['-e', '', '--'], () => {}), 0);
});
