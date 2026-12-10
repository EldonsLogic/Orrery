import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { escapedTags } from './check-export-escaped-tags.mjs';

const page = (body) => `<!DOCTYPE html><html><head><title>t</title></head><body>${body}</body></html>`;

test('real tags and plain escaped text pass', () => {
  assert.deepEqual(escapedTags(page('<h1>a <bdi>Seshna</bdi> b</h1><p>1 &lt; 2 and 3 &gt; 2</p>')), []);
});
test('a tag shown as text in a heading fails', () => {
  assert.deepEqual(escapedTags(page('<h1>a &lt;bdi&gt;Seshna&lt;/bdi&gt; b</h1>')), ['&lt;bdi&gt;', '&lt;/bdi&gt;']);
});
test('a tag shown as text in an attribute fails, with or without attributes of its own', () => {
  assert.deepEqual(escapedTags(page('<meta name="description" content="&lt;b class=&quot;x&quot;&gt;y">')), ['&lt;b class=&quot;x&quot;&gt;']);
});
test('script and style bodies are not page text', () => {
  assert.deepEqual(escapedTags(page('<script>self.x("&lt;bdi&gt;")</script><style>/* &lt;b&gt; */</style>')), []);
});

const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'check-export-escaped-tags.mjs');
test('the CLI fails on an export with escaped tag text and passes a clean one', () => {
  const dir = mkdtempSync(join(tmpdir(), 'escaped-tags-'));
  try {
    mkdirSync(join(dir, 'ar', 'facts'), { recursive: true });
    writeFileSync(join(dir, 'index.html'), page('<h1><bdi>Seshna</bdi></h1>'));
    writeFileSync(join(dir, 'ar', 'facts', 'index.html'), page('<h1>&lt;bdi&gt;Seshna&lt;/bdi&gt;</h1>'));
    const bad = spawnSync(process.execPath, [SCRIPT, dir], { encoding: 'utf8' });
    assert.equal(bad.status, 1);
    assert.match(bad.stderr, /ar\/facts\/index\.html/);
    writeFileSync(join(dir, 'ar', 'facts', 'index.html'), page('<h1><bdi>Seshna</bdi></h1>'));
    const good = spawnSync(process.execPath, [SCRIPT, dir], { encoding: 'utf8' });
    assert.equal(good.status, 0, good.stderr);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
