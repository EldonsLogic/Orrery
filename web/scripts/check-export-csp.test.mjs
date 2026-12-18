import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { assetOrigins, checkPage, cspHash, isExecutableType, parseAttrs, policyFor, sourceMatches, urlPathOf } from './check-export-csp.mjs';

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

// WEB-053 follow-up (PR 584 review M1 to M4).
test('M2: script-src is an allow-list; script-src-elem, script-src-attr and loose sources fail', () => {
  const pol = (extra, src = `'self' ${cspHash(BOOT)}`) => `default-src 'self'; script-src ${src}; ${extra}`.replace(/; $/, '');
  assert.deepEqual(checkPage(page(''), pol("object-src 'none'")), []);
  assert.match(checkPage(page(''), pol("script-src-elem 'self' 'unsafe-inline'")).join(), /script-src-elem/);
  assert.match(checkPage(page(''), pol("script-src-attr 'unsafe-inline'")).join(), /script-src-attr/);
  for (const bad of ["'strict-dynamic'", "'wasm-unsafe-eval'", 'https://*', '*.example.com', 'https://cdn.example', 'filesystem:', 'https:'])
    assert.match(checkPage(page(''), pol("object-src 'none'", `'self' ${cspHash(BOOT)} ${bad}`)).join(), /script-src allows/, bad);
  assert.deepEqual(checkPage(page(''), `default-src 'self'; script-src 'none'`.replace("'none'", `'self' ${cspHash(BOOT)}`)), []);
});
test('M4: every NEXT_PUBLIC_ASSET_ORIGIN origin must be in img-src', () => {
  const pol = (img) => `default-src 'self'; script-src 'self' ${cspHash(BOOT)}; img-src ${img}`;
  assert.deepEqual(checkPage(page(''), pol("'self' data:"), 'p', []), []);
  assert.match(checkPage(page(''), pol("'self' data:"), 'p', ['https://cdn.example']).join(), /img-src.*https:\/\/cdn\.example/);
  assert.deepEqual(checkPage(page(''), pol("'self' https://cdn.example"), 'p', ['https://cdn.example']), []);
  assert.match(checkPage(page(''), `default-src 'self'; script-src 'self' ${cspHash(BOOT)}`, 'p', ['https://cdn.example']).join(), /img-src/);
  assert.deepEqual(assetOrigins('https://a.example/logo, https://b.example'), ['https://a.example', 'https://b.example']);
  assert.deepEqual(assetOrigins(undefined), []);
});
test('M3: sourceMatches accepts the named lookahead form, not the unnamed group', () => {
  const src = '/:path((?!design-system(?:/|$)).*)';
  assert.equal(sourceMatches(src, '/login/'), true);
  assert.equal(sourceMatches(src, '/design-system/'), false);
  assert.equal(sourceMatches(src, '/design-system'), false);
  assert.equal(sourceMatches('/design-system', '/design-system'), true);
  assert.throws(() => sourceMatches('/:a/:b', '/x/y'), /unsupported/);
});
test('M1: both scripts run through a symlinked path', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'csp-link-'));
  try {
    symlinkSync(here, join(dir, 'scripts'));
    mkdirSync(join(dir, 'out/en'), { recursive: true });
    const vercel = join(dir, 'vercel.json');
    writeFileSync(vercel, JSON.stringify({ headers: [{ source: '/(.*)', headers: [{ key: 'Content-Security-Policy', value: POLICY }] }] }));
    writeFileSync(join(dir, 'out/en/index.html'), page('<script>alert(1)</script>'));
    const chk = spawnSync(process.execPath, [join(dir, 'scripts/check-export-csp.mjs'), join(dir, 'out'), vercel], { encoding: 'utf8' });
    assert.equal(chk.status, 1);
    const ext = spawnSync(process.execPath, [join(dir, 'scripts/externalize-inline-scripts.mjs'), join(dir, 'out'), vercel], { encoding: 'utf8' });
    assert.match(ext.stdout, /1 pages rewritten/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
test('M4: the CLI reads NEXT_PUBLIC_ASSET_ORIGIN from the environment', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const dir = mkdtempSync(join(tmpdir(), 'csp-env-'));
  try {
    mkdirSync(join(dir, 'out'), { recursive: true });
    const vercel = join(dir, 'vercel.json');
    writeFileSync(vercel, JSON.stringify({ headers: [{ source: '/(.*)', headers: [{ key: 'Content-Security-Policy', value: `${POLICY}; img-src 'self'` }] }] }));
    writeFileSync(join(dir, 'out/index.html'), page(''));
    const run = (origin) =>
      spawnSync(process.execPath, [join(here, 'check-export-csp.mjs'), join(dir, 'out'), vercel], {
        encoding: 'utf8',
        env: { ...process.env, NEXT_PUBLIC_ASSET_ORIGIN: origin },
      });
    assert.equal(run('').status, 0);
    const bad = run('https://cdn.example/logos');
    assert.equal(bad.status, 1);
    assert.match(bad.stderr, /img-src lacks asset origin https:\/\/cdn\.example/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

const BOOT_ONLY = "default-src 'self'; script-src 'self'";
const problemsOf = (body) => checkPage(body, BOOT_ONLY);

test('L1: inline handlers in any case, after a quote or a slash, and on script tags fail', () => {
  for (const body of [
    '<button onClick="x()">',
    '<img src="x"onerror="x()">',
    '<svg/onload=x()>',
    "<img alt='a>b' onload=x()>",
    '<script src="/a.js" onerror="x()"></script>',
  ])
    assert.match(problemsOf(body).join('\n'), /inline event handler/, body);
  for (const body of ['<a href="/x/onboarding=1">', '<meta content="turn onload=x off">', '<p>online = yes</p>'])
    assert.deepEqual(problemsOf(body), [], body);
});

test('L2: the first duplicate attribute wins, and a src that resolves to another host fails', () => {
  assert.equal(parseAttrs('src="/a.js" SRC="/b.js"').get('src'), '/a.js');
  for (const body of [
    '<script src="https://evil.example/x.js" src="/a.js"></script>',
    '<script src="/\\evil.example/x.js"></script>',
    '<script src="/\t/evil.example/x.js"></script>',
  ])
    assert.match(problemsOf(body).join('\n'), /not same-origin/, body);
});

test('L3: a conditional rule that sets the CSP is refused', () => {
  for (const key of ['has', 'missing']) {
    const rule = { source: '/(.*)', [key]: [{ type: 'header', key: 'x' }], headers: [{ key: 'Content-Security-Policy', value: 'a' }] };
    assert.throws(() => policyFor({ headers: [rule] }, '/'), /has or missing/);
    const other = { ...rule, headers: [{ key: 'X-Robots-Tag', value: 'noindex' }] };
    assert.equal(policyFor({ headers: [other] }, '/'), undefined);
  }
});

test('L5: an empty script needs no hash; a script inside <svg> is inline whatever its src', () => {
  assert.deepEqual(problemsOf('<script></script>'), []);
  assert.match(problemsOf('<svg><script>a()</script></svg>').join('\n'), /inline script/);
  assert.match(problemsOf('<svg><script src="/a.js">a()</script></svg>').join('\n'), /inline script/);
  assert.deepEqual(problemsOf('<svg/><script src="/a.js"></script>'), []);
  assert.deepEqual(problemsOf('<svg></svg><script src="/a.js"></script>'), []);
});

test('L4: only HTML whitespace separates attributes, so odd whitespace cannot hide a handler', () => {
  for (const body of ['<img x=\u00a0 onclick=alert(1)>', '<img x=\u000b onclick=alert(1)>', '<img\fonclick=x()>', '<img\ta\r\nonload = x()>'])
    assert.match(problemsOf(body).join('\n'), /inline event handler/, JSON.stringify(body));
  assert.deepEqual(problemsOf('<p x=a\u00a0onclick=x()>'), []);
});

test('L1: a script inside <svg> that loads by href or xlink:href must be same-origin', () => {
  for (const a of ['href', 'xlink:href']) {
    assert.match(problemsOf(`<svg><script ${a}="https://evil.example/x.js"></script></svg>`).join('\n'), /not same-origin/, a);
    assert.deepEqual(problemsOf(`<svg><script ${a}="/x.js"></script></svg>`), [], a);
  }
  assert.deepEqual(problemsOf('<script href="https://evil.example/x.js" src="/a.js"></script>'), []);
});

test('L3: the inline-script problem names <svg> when that is why src was ignored', () => {
  assert.match(problemsOf('<svg><script src="/a.js">a()</script></svg>').join('\n'), /inside <svg>/);
});
