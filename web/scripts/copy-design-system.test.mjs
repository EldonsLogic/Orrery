// WEB-019: the design-system pages are copied unchanged into the static export.
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { PAGES, SOURCE, copyDesignSystem } from './copy-design-system.mjs';

test('copies each page byte for byte and adds index.html', () => {
  const out = mkdtempSync(join(tmpdir(), 'ds-'));
  try {
    copyDesignSystem(out);
    for (const p of PAGES) assert.equal(readFileSync(join(out, 'design-system', p), 'utf8'), readFileSync(join(SOURCE, p), 'utf8'));
    assert.equal(readFileSync(join(out, 'design-system/index.html'), 'utf8'), readFileSync(join(SOURCE, 'preview.html'), 'utf8'));
  } finally { rmSync(out, { recursive: true }); }
});

test('fails when there is no build output', () => {
  assert.throws(() => copyDesignSystem(join(tmpdir(), 'ds-missing-xyz')), /build output not found/);
});
