import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { PAIRS_ALL, evaluate, mix, proposedCss, ratio, readSource, readThemes, tokenCss } from './check-contrast.mjs';

// Pairs that fail AA and are tracked in docs/specs/qa-014-accessibility-audit.md (A-12). Token values are generated and not
// edited here; a listed pair runs as a known failure (node:test todo) so CI stays green. Format: 'mode id' -> reason.
const KNOWN = {};

const themes = readThemes(tokenCss(), proposedCss());

test('ratio matches published WCAG values', () => {
  assert.equal(ratio('#000000', '#ffffff').toFixed(2), '21.00');
  assert.equal(ratio('#767676', '#ffffff').toFixed(2), '4.54');
  assert.equal(mix('#000000', 0.5, '#ffffff'), '#808080');
});

test('both themes are read from the brand tokens', () => {
  for (const mode of ['light', 'dark']) {
    for (const k of ['color-background', 'color-surface', 'color-text', 'color-primary', 'color-success', 'color-warning', 'color-danger']) {
      assert.match(themes[mode][k], /^#[0-9A-F]{6}$/i, `${mode} ${k}`);
    }
  }
  assert.notEqual(themes.light['color-background'], themes.dark['color-background']);
});

test('every pair is traceable to a CSS module snippet', () => {
  for (const p of PAIRS_ALL) assert.ok(readSource(p.file).includes(p.snippet), `${p.id}: "${p.snippet}" not found in ${p.file}`);
});

test('the upcoming build-stage name is on the contrast list (muted text, not dimmed text)', () => {
  for (const bn of ['surface', 'background']) {
    const p = PAIRS_ALL.find((x) => x.id === `stage-upcoming/${bn}`);
    assert.ok(p, `stage-upcoming/${bn} missing`);
    assert.equal(p.file, 'components/marks/Marks.module.css');
    assert.equal(p.min, 4.5);
  }
});

for (const r of evaluate(themes)) {
  const key = `${r.mode} ${r.id}`;
  const name = `${key}: ${r.label} >= ${r.min}:1`;
  const body = () => assert.ok(r.ratio >= r.min, `${key} is ${r.ratio.toFixed(2)}:1, needs ${r.min}:1`);
  if (KNOWN[key]) test(name, { todo: KNOWN[key] }, body);
  else test(name, body);
}

test('the CLI exits 0 and says ok when every pair passes', () => {
  const r = spawnSync(process.execPath, [fileURLToPath(import.meta.resolve('./check-contrast.mjs'))], { encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /check-contrast: ok/);
});

test('tinted glass reads the page band share from foundation.css, not a copied number (PR 373 review Low 3)', async () => {
  const fs = await import('node:fs');
  const src = fs.readFileSync(fileURLToPath(import.meta.resolve('./check-contrast.mjs')), 'utf8');
  assert.match(src, /--page-band:\\s\*color-mix/);
  assert.doesNotMatch(src, /mix\(c\.primary, 0\.04,/);
  assert.ok(PAIRS_ALL.some((p) => p.id === 'glass-tinted-text/white'));
});

test('the chat user turn and the tablet rail tooltip are on the contrast list (WEB-029)', () => {
  assert.ok(PAIRS_ALL.some((p) => p.id === 'user-pill'));
  assert.ok(PAIRS_ALL.some((p) => p.id === 'rail-tooltip'));
});

test('the current nav icon and its start-edge indicator (primary on the 14% tint over glass) are on the contrast list', () => {
  for (const bn of ['white', 'black']) assert.ok(PAIRS_ALL.some((p) => p.id === `glass-current-nav-icon/${bn}` && p.min === 3), bn);
});

test('the dimmed upcoming build-stage mark (primary at 70% on the page band) is on the contrast list at 3:1', () => {
  assert.ok(PAIRS_ALL.some((p) => p.id === 'stage-upcoming-mark/band' && p.min === 3));
});

test('muted text of the component requests is on the contrast list, also on the hover and selected tint (WEB-029)', () => {
  for (const on of ['surface', 'background', 'hover', 'selected']) assert.ok(PAIRS_ALL.some((p) => p.id === `request-muted/${on}` && p.min === 4.5), on);
  // The tints come from the tokens, in both themes, as a colour and its share.
  for (const mode of ['light', 'dark']) {
    for (const state of ['state-hover', 'state-selected']) {
      const [colour, share] = themes[mode][state];
      assert.match(colour, /^#[0-9a-f]{6}$/, `${mode} ${state}`);
      assert.ok(share > 0 && share < 1, `${mode} ${state}`);
    }
  }
  assert.deepEqual(readThemes(':root { --state-hover: rgba(18,21,27,0.06); } :root[data-theme="dark"] {}').light['state-hover'], ['#12151b', 0.06]);
});
