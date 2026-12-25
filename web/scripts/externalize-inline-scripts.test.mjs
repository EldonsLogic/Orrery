import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { checkExport, cspHash } from './check-export-csp.mjs';
import { externalizeExport, externalizePage, INLINE_DIR } from './externalize-inline-scripts.mjs';

const BOOT = "try{var t=1}catch(e){}";
const PAYLOAD = 'self.__next_f.push([1,"a\\u003c/script>"])';
const html = [
  `<html><head><script>${BOOT}</script><script src="/c.js" async=""></script></head><body><p>x</p>`,
  '<script type="application/ld+json">{"@type":"Organization"}</script>',
  '<script id="_R_">(globalThis.TURBOPACK=globalThis.TURBOPACK||[]).push(1)</script>',
  '<script>(self.__next_f=self.__next_f||[]).push([0])</script>',
  `<script>${PAYLOAD}</script>`,
  '<script type="module">import "/m.js"</script>',
  '</body></html>',
].join('');

test('moves classic inline scripts to hashed files, in place and in order, keeping attributes', () => {
  const { html: out, files } = externalizePage(html, new Set([cspHash(BOOT)]));
  assert.equal(files.length, 2);
  const srcs = [...out.matchAll(/<script src="\/_next\/static\/inline\/([0-9a-f]{32}\.js)"([^>]*)>/g)];
  assert.deepEqual(srcs.map((m) => m[2]), [' id="_R_"', '']);
  assert.deepEqual(srcs.map((m) => files.find((f) => f.name === m[1]).text), [
    '(globalThis.TURBOPACK=globalThis.TURBOPACK||[]).push(1)',
    `(self.__next_f=self.__next_f||[]).push([0])\n;\n${PAYLOAD}`,
  ]);
  assert.ok(out.indexOf('<p>x</p>') < out.indexOf('/_next/static/inline/'), 'replacement stays where the inline script was');
});
test('keeps the hashed boot script inline, and leaves data blocks and modules alone', () => {
  const { html: out } = externalizePage(html, new Set([cspHash(BOOT)]));
  assert.ok(out.includes(`<script>${BOOT}</script>`));
  assert.ok(out.includes('<script type="application/ld+json">{"@type":"Organization"}</script>'));
  assert.ok(out.includes('<script type="module">import "/m.js"</script>'));
});
test('drops async and defer so the moved script still runs synchronously', () => {
  const { html: out } = externalizePage('<script async defer="">a()</script>', new Set());
  assert.match(out, /^<script src="\/_next\/static\/inline\/[0-9a-f]{32}\.js"><\/script>$/);
});
test('is idempotent', () => {
  const once = externalizePage(html, new Set([cspHash(BOOT)])).html;
  assert.equal(externalizePage(once, new Set([cspHash(BOOT)])).html, once);
});

test('on an export, the result passes check-export-csp; a module script still fails it', () => {
  const dir = mkdtempSync(join(tmpdir(), 'ext-'));
  try {
    const out = join(dir, 'out');
    mkdirSync(join(out, 'en'), { recursive: true });
    const vercel = join(dir, 'vercel.json');
    const policy = `default-src 'self'; script-src 'self' ${cspHash(BOOT)}`;
    writeFileSync(vercel, JSON.stringify({ headers: [{ source: '/(.*)', headers: [{ key: 'Content-Security-Policy', value: policy }] }] }));
    writeFileSync(join(out, 'en/index.html'), html.replace('<script type="module">import "/m.js"</script>', ''));
    writeFileSync(join(out, 'index.html'), html);
    const r = externalizeExport(out, vercel);
    assert.deepEqual(r, { pages: 2, files: 2 });
    assert.equal(readdirSync(join(out, INLINE_DIR)).length, 2);
    const { problems } = checkExport(out, vercel);
    assert.equal(problems.length, 1);
    assert.match(problems[0], /^\/: inline script/);
    const moved = readdirSync(join(out, INLINE_DIR)).map((f) => readFileSync(join(out, INLINE_DIR, f), 'utf8'));
    assert.ok(moved.some((text) => text.endsWith(PAYLOAD)));
    assert.ok(existsSync(join(out, 'en/index.html')));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('L4: unquoted async and defer, and integrity in any form, are dropped', () => {
  const { html: out } = externalizePage('<script async=async DEFER=defer integrity=sha256-ab+c= id=k data-x="a defer b">a()</script>', new Set());
  assert.match(out, /^<script src="\/_next\/static\/inline\/[0-9a-f]{32}\.js" id=k data-x="a defer b"><\/script>$/);
  const quoted = externalizePage('<script integrity="sha256-x" defer="defer">a()</script>', new Set()).html;
  assert.match(quoted, /^<script src="\/_next\/static\/inline\/[0-9a-f]{32}\.js"><\/script>$/);
});

test('L5: an empty script and a script inside <svg> are left as they are', () => {
  for (const page of ['<script></script>', '<svg><g><script>a()</script></g></svg>']) {
    const r = externalizePage(page, new Set());
    assert.equal(r.html, page);
    assert.deepEqual(r.files, []);
  }
  assert.equal(externalizePage('<svg></svg><script>a()</script>', new Set()).files.length, 1);
});

test('neighbouring scripts become one file that runs them in order', () => {
  // The second script starts with "(": joined without a separator it would call the result of the first.
  const { html: out, files } = externalizePage('<script>log.push(1)</script>\n<script>(() => log.push(2))() // end</script><script async="">log.push(3)</script>', new Set());
  assert.equal(files.length, 1);
  assert.equal(out, `<script src="/${INLINE_DIR}/${files[0].name}"></script>`);
  const log = [];
  new Function('log', files[0].text)(log);
  assert.deepEqual(log, [1, 2, 3]);
});

test('anything between two scripts, or an attribute on either, keeps them apart', () => {
  for (const page of [
    '<script>a()</script><p>x</p><script>b()</script>',
    '<script>a()</script><script src="/c.js"></script><script>b()</script>',
    `<script>a()</script><script>${BOOT}</script><script>b()</script>`,
    '<script>a()</script><script type="application/ld+json">{}</script><script>b()</script>',
    '<script id="x">a()</script><script>b()</script>',
    '<script>a()</script><script id="x">b()</script>',
  ]) {
    assert.equal(externalizePage(page, new Set([cspHash(BOOT)])).files.length, 2, page);
  }
});

test('two runs that start with the same script get two files', () => {
  const { html: out, files } = externalizePage('<script>a()</script><script>b()</script><p>x</p><script>a()</script><script>c()</script>', new Set());
  assert.deepEqual(files.map((f) => f.text), ['a()\n;\nb()', 'a()\n;\nc()']);
  assert.equal(new Set(files.map((f) => f.name)).size, 2);
  assert.deepEqual([...out.matchAll(/inline\/([0-9a-f]{32}\.js)/g)].map((m) => m[1]), files.map((f) => f.name));
});
