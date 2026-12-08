import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkPage, cspHash, isExecutableType, parseAttrs, policyFor, urlPathOf } from './check-export-csp.mjs';

const BOOT = "try{document.documentElement.dataset.x='1'}catch(e){}";
const POLICY = `default-src 'self'; script-src 'self' ${cspHash(BOOT)}; object-src 'none'`;
const page = (body) => `<!DOCTYPE html><html><head><script>${BOOT}</script></head><body>${body}</body></html>`;

test('a page whose only inline script is hashed passes', () => {
  assert.deepEqual(checkPage(page('<script src="/_next/a.js" async=""></script>'), POLICY), []);
});
test('an unhashed inline script fails', () => {
  const p = checkPage(page('<script>self.__next_f.push([0])</script>'), POLICY);
  assert.equal(p.length, 1);
  assert.match(p[0], /not in script-src/);
});
test('a changed boot script fails', () => {
  assert.equal(checkPage(page('').replace(BOOT, `${BOOT} `), POLICY).length, 1);
});
test('hash uses the newline-normalised text the browser sees', () => {
  assert.equal(cspHash('a\r\nb'), cspHash('a\nb'));
});
test('JSON-LD data blocks are not executed and need no hash; module, importmap and JS types do', () => {
  assert.deepEqual(checkPage(page('<script type="application/ld+json">{"a":1}</script>'), POLICY), []);
  for (const t of ['module', 'importmap', 'speculationrules', 'text/javascript', 'application/javascript', '']) {
    assert.equal(isExecutableType(parseAttrs(` type="${t}"`)), true, t);
  }
  assert.equal(isExecutableType(parseAttrs(' id="_R_"')), true);
});
test("'unsafe-inline' or 'unsafe-eval' in script-src fails even if every hash is listed", () => {
  for (const bad of ["'unsafe-inline'", "'unsafe-eval'", "'unsafe-hashes'", '*', 'https:', 'data:']) {
    assert.match(checkPage(page(''), POLICY.replace("script-src 'self'", `script-src 'self' ${bad}`)).join(), /allows/, bad);
  }
});
test('falls back to default-src when script-src is absent', () => {
  assert.deepEqual(checkPage(page(''), `default-src 'self' ${cspHash(BOOT)}`), []);
});
test('no enforced policy fails', () => {
  assert.match(checkPage(page(''), undefined).join(), /no enforced/);
});
test('inline event handlers and javascript: URLs fail', () => {
  assert.match(checkPage(page('<button onclick="x()">b</button>'), POLICY).join(), /event handler onclick/);
  assert.match(checkPage(page('<a href="javascript:alert(1)">a</a>'), POLICY).join(), /javascript: URL/);
});
test('cross-origin script src fails', () => {
  assert.match(checkPage(page('<script src="https://cdn.example/x.js"></script>'), POLICY).join(), /not same-origin/);
  assert.match(checkPage(page('<script src="//cdn.example/x.js"></script>'), POLICY).join(), /not same-origin/);
});
test('a script tag the scanner cannot parse fails instead of being skipped', () => {
  assert.match(checkPage(page('<script>never closed'), POLICY).join(), /cannot verify/);
});
test('policyFor picks the matching rule and refuses overlapping CSP rules', () => {
  const vercel = {
    headers: [
      { source: '/((?!design-system/).*)', headers: [{ key: 'Content-Security-Policy', value: 'A' }] },
      { source: '/design-system/(.*)', headers: [{ key: 'Content-Security-Policy', value: 'B' }] },
    ],
  };
  assert.equal(policyFor(vercel, '/en/'), 'A');
  assert.equal(policyFor(vercel, '/design-system/index.html'), 'B');
  vercel.headers.push({ source: '/(.*)', headers: [{ key: 'content-security-policy', value: 'C' }] });
  assert.throws(() => policyFor(vercel, '/en/'), /2 Content-Security-Policy rules/);
});
test('urlPathOf maps export files to the URLs Vercel serves', () => {
  assert.equal(urlPathOf('/o', '/o/index.html'), '/');
  assert.equal(urlPathOf('/o', '/o/en/about/index.html'), '/en/about/');
  assert.equal(urlPathOf('/o', '/o/404.html'), '/404.html');
});

test('CLI fails on a miss and passes on a clean export', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'csp-'));
  try {
    mkdirSync(join(dir, 'out/en'), { recursive: true });
    const vercel = join(dir, 'vercel.json');
    writeFileSync(vercel, JSON.stringify({ headers: [{ source: '/(.*)', headers: [{ key: 'Content-Security-Policy', value: POLICY }] }] }));
    writeFileSync(join(dir, 'out/en/index.html'), page('<script src="/x.js"></script>'));
    const run = () => spawnSync(process.execPath, [join(here, 'check-export-csp.mjs'), join(dir, 'out'), vercel], { encoding: 'utf8' });
    assert.equal(run().status, 0);
    writeFileSync(join(dir, 'out/en/index.html'), page('<script>alert(1)</script>'));
    const r = run();
    assert.equal(r.status, 1);
    assert.match(r.stderr, /\/en\/: inline script/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
