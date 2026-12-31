import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { randomBytes } from 'node:crypto';
import test from 'node:test';
import { createHandler } from './handler.mjs';
import { LIMITS, memoryStore } from './ratelimit.mjs';
import { signConfirmation, signToken } from './tokens.mjs';

const keys = { pay: { active: 'k1', secrets: { k1: 'p'.repeat(43) } }, accept: { active: 'k1', secrets: { k1: 'a'.repeat(43) } }, unsubscribe: { active: 'k1', secrets: { k1: 'u'.repeat(43) } } };
const T0 = Date.UTC(2030, 0, 1);
let nowMs = T0;
const now = () => nowMs;
const calls = [];
const port = {
  async payStart(ref) { calls.push(['pay', ref]); return { status: 'ok', redirectUrl: 'https://pay.example.test/checkout/abc' }; },
  async unsubscribe(ref) { calls.push(['unsub', ref]); return { status: 'ok' }; },
  async acceptDocument() { return { title: 'Terms of supply', version: 'v7' }; },
  async accept(ref, nonce, ev) { calls.push(['accept', ref, ev.at, ev.docVersion]); return ev.docVersion === 'v7' ? { status: 'ok' } : { status: 'stale' }; },
  async storefront(slug) { return slug === 'demo-shop' ? { slug } : null; },
};
const mkHandler = (over = {}) => createHandler({ keys, port, payHosts: ['pay.example.test'], store: memoryStore(), now, ...over });
const num = () => randomBytes(9).toString('base64url');
const tok = (purpose, ttl = 3600) => signToken(keys, { purpose, ref: 'ref_synth_0001', nonce: num(), ttlSeconds: ttl, now });
const proof = (t, rev = 'v7') => { const p = JSON.parse(Buffer.from(t.split('.')[3], 'base64url').toString()); return signConfirmation(keys, { ref: p.r, nonce: p.n, rev }); };
const acceptForm = (t, rev = 'v7') => form(`v=${rev}&c=${proof(t, rev)}`);
const get = (h, path, init = {}) => h(new Request(`https://public.test${path}`, init));
const post = (h, path, init = {}) => h(new Request(`https://public.test${path}`, { method: 'POST', ...init }));
const form = (body) => ({ headers: { 'content-type': 'application/x-www-form-urlencoded' }, body });

test('GET never acts: scanner prefetch of an unsubscribe link changes nothing', async () => {
  calls.length = 0;
  const r = await get(mkHandler(), `/unsubscribe/${tok('unsubscribe')}`);
  assert.equal(r.status, 200);
  assert.match(await r.text(), /<form method="post"/);
  assert.equal(calls.length, 0);
});

test('POST unsubscribe and accept act through the port', async () => {
  calls.length = 0;
  const h = mkHandler();
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
  const at = tok('accept');
  assert.equal((await post(h, `/accept/${at}`, acceptForm(at))).status, 200);
  assert.deepEqual(calls.map((c) => c[0]), ['unsub', 'accept']);
  assert.equal(calls[1][2], new Date(T0).toISOString());
  assert.equal(calls[1][3], 'v7');
});

test('pay: POST redirects 303 only to an allow-listed https host', async () => {
  const r = await post(mkHandler(), `/pay/${tok('pay')}`);
  assert.equal(r.status, 303);
  assert.equal(r.headers.get('location'), 'https://pay.example.test/checkout/abc');
  for (const redirectUrl of ['javascript:alert(1)', 'https://evil.test/x', 'https://pay.example.test@evil.test/x', 'https://pay.example.test:8443/x', 'https://u:p@pay.example.test/x', 'http://pay.example.test/x']) {
    const h = mkHandler({ port: { ...port, payStart: async () => ({ status: 'ok', redirectUrl }) } });
    assert.equal((await post(h, `/pay/${tok('pay')}`)).status, 503);
  }
  assert.equal((await post(mkHandler({ payHosts: [] }), `/pay/${tok('pay')}`)).status, 503);
});

test('wrong purpose, bad and expired tokens are refused with plain messages', async () => {
  const h = mkHandler();
  assert.equal((await get(h, `/pay/${tok('unsubscribe')}`)).status, 400);
  assert.equal((await get(h, '/pay/garbage')).status, 400);
  const old = tok('pay', 60);
  nowMs = T0 + 120_000;
  const r = await get(h, `/pay/${old}?lang=en`);
  nowMs = T0;
  assert.equal(r.status, 410);
  assert.match(await r.text(), /This link has expired/);
});

test('fails closed: no keys, no port or a port error gives 503 without leaking detail', async () => {
  assert.equal((await get(createHandler({ keys: null, port, now }), `/pay/${tok('pay')}`)).status, 503);
  assert.equal((await get(createHandler({ keys, port: null, now }), `/pay/${tok('pay')}`)).status, 503);
  const boom = mkHandler({ port: { ...port, unsubscribe: async () => { throw new Error('db down'); } } });
  const r = await post(boom, `/unsubscribe/${tok('unsubscribe')}`);
  assert.equal(r.status, 503);
  assert.doesNotMatch(await r.text(), /db down/);
});

test('used refs: pay and accept answer plainly (never "not valid"), unsubscribe stays idempotent, unknown unsubscribe shows done', async () => {
  const used = { ...port, payStart: async () => ({ status: 'used' }), accept: async () => ({ status: 'used' }), unsubscribe: async () => ({ status: 'used' }) };
  const h = mkHandler({ port: used });
  const pay = await post(h, `/pay/${tok('pay')}?lang=en`);
  assert.equal(pay.status, 409);
  const payText = await pay.text();
  assert.match(payText, /already paid/);
  assert.doesNotMatch(payText, /not valid/);
  const at = tok('accept');
  const acc = await post(h, `/accept/${at}?lang=en`, acceptForm(at));
  assert.equal(acc.status, 409);
  assert.match(await acc.text(), /already used and your answer is recorded/);
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
  const unknown = mkHandler({ port: { ...port, unsubscribe: async () => ({ status: 'unknown' }) } });
  assert.equal((await post(unknown, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
});

test('pay redirect sends the parsed URL; a repeat POST works again when the port is idempotent', async () => {
  const h = mkHandler({ port: { ...port, payStart: async () => ({ status: 'ok', redirectUrl: 'HTTPS://PAY.example.test:443/a b' }) } });
  const t = tok('pay');
  for (let i = 0; i < 2; i++) {
    const r = await post(h, `/pay/${t}`);
    assert.equal(r.status, 303);
    assert.equal(r.headers.get('location'), 'https://pay.example.test/a%20b');
  }
});

test('a host that fails the hostname check is neither in the CSP nor redirectable', async () => {
  const bad = "evil.test; script-src *";
  const h = mkHandler({ payHosts: ['pay.example.test', bad], port: { ...port, payStart: async () => ({ status: 'ok', redirectUrl: 'https://evil.test/x' }) } });
  const r = await get(h, `/pay/${tok('pay')}`);
  assert.doesNotMatch(r.headers.get('content-security-policy'), /evil|script-src \*/);
  assert.equal((await post(h, `/pay/${tok('pay')}`)).status, 503);
});

test('cross-site POST is refused (Origin or Sec-Fetch-Site); other methods are 405', async () => {
  const h = mkHandler();
  assert.equal((await post(h, `/accept/${tok('accept')}`, { headers: { origin: 'https://evil.test' } })).status, 403);
  assert.equal((await post(h, `/accept/${tok('accept')}`, { headers: { 'sec-fetch-site': 'cross-site' } })).status, 403);
  assert.equal((await post(h, `/accept/${tok('accept')}`, { ...acceptForm(tok('accept')), headers: { origin: 'https://public.test' } })).status, 400); // wrong nonce in the proof: refused before the port
  const ot = tok('accept');
  assert.equal((await post(h, `/accept/${ot}`, { ...acceptForm(ot), headers: { 'content-type': 'application/x-www-form-urlencoded', origin: 'https://public.test' } })).status, 200);
  assert.equal((await get(h, '/pay/x', { method: 'DELETE' })).status, 405);
});

test('rate limit: a verified token is limited per ref, not per address', async () => {
  const h = mkHandler();
  const t = tok('pay');
  const hdr = { headers: { 'x-vercel-forwarded-for': '198.51.100.7' } };
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await get(h, `/pay/${t}`, hdr)).status, 200);
  const r = await get(h, `/pay/${t}`, hdr);
  assert.equal(r.status, 429);
  assert.ok(Number(r.headers.get('retry-after')) > 0);
  // same ref from another address is still limited; another ref from the limited address is not
  assert.equal((await get(h, `/pay/${t}`, { headers: { 'x-vercel-forwarded-for': '198.51.100.8' } })).status, 429);
  const other = signToken(keys, { purpose: 'pay', ref: 'ref_synth_0002', nonce: num(), ttlSeconds: 3600, now });
  assert.equal((await get(h, `/pay/${other}`, hdr)).status, 200);
});

test('a shared address full of failed guesses never blocks an unsubscribe, and many people behind one address are not limited together', async () => {
  const h = mkHandler();
  const hdr = { headers: { 'x-vercel-forwarded-for': '198.51.100.20' } };
  for (let i = 0; i < LIMITS.invalid.limit + 5; i++) await get(h, `/unsubscribe/bad${i}`, hdr);
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`, hdr)).status, 200);
  for (let i = 0; i < LIMITS.unsubscribe.limit + 5; i++) {
    const u = signToken(keys, { purpose: 'unsubscribe', ref: `ref_synth_u${String(i).padStart(4, '0')}`, nonce: num(), ttlSeconds: 3600, now });
    assert.equal((await post(h, `/unsubscribe/${u}`, hdr)).status, 200);
  }
});

test('one holder of one unsubscribe token is bounded per ref', async () => {
  let n = 0;
  const h = mkHandler({ port: { ...port, unsubscribe: async () => { n++; return { status: 'ok' }; } } });
  const t = tok('unsubscribe');
  let last;
  for (let i = 0; i < LIMITS.unsubscribe.limit + 3; i++) last = await post(h, `/unsubscribe/${t}`);
  assert.equal(last.status, 429);
  assert.equal(n, LIMITS.unsubscribe.limit);
});

test('guessing slows for real: once the invalid bucket is full, pay and accept refuse before verifying, even a correct token', async () => {
  const h = mkHandler();
  const hdr = { headers: { 'x-vercel-forwarded-for': '198.51.100.9' } };
  for (let i = 0; i < LIMITS.invalid.limit; i++) assert.equal((await get(h, `/pay/bad${i}`, hdr)).status, 400);
  assert.equal((await get(h, `/pay/bad-next`, hdr)).status, 429);
  assert.equal((await get(h, `/pay/${tok('pay')}`, hdr)).status, 429);
  assert.equal((await get(h, `/accept/${tok('accept')}`, hdr)).status, 429);
  // another address is unaffected
  assert.equal((await get(h, `/pay/${tok('pay')}`, { headers: { 'x-vercel-forwarded-for': '198.51.100.10' } })).status, 200);
});

test('a failing rate-limit store: pay fails closed (503), unsubscribe fails open', async () => {
  const broken = { hit: async () => { throw new Error('store down'); }, get: async () => { throw new Error('store down'); } };
  const h = mkHandler({ store: broken });
  assert.equal((await get(h, `/pay/${tok('pay')}`)).status, 503);
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
});

test('missing client address header: logged once a minute in production, same strict bucket, no higher limit', async () => {
  const logs = [];
  const h = mkHandler({ production: true, logger: { error: (m) => logs.push(m) } });
  for (let i = 0; i < 3; i++) await get(h, '/x');
  assert.equal(logs.length, 1);
  assert.doesNotMatch(logs[0], /token|198\./);
  const quiet = [];
  await get(mkHandler({ logger: { error: (m) => quiet.push(m) } }), '/x');
  assert.equal(quiet.length, 0);
  const s = memoryStore();
  const h2 = mkHandler({ store: s });
  for (let i = 0; i < LIMITS.store.limit; i++) assert.equal((await get(h2, '/store/demo-shop')).status, 200);
  assert.equal((await get(h2, '/store/demo-shop')).status, 429);
});

test('result pages announce themselves to screen readers', async () => {
  const h = mkHandler();
  assert.match(await (await get(h, '/pay/garbage')).text(), /<p role="alert">/);
  assert.match(await (await post(h, `/unsubscribe/${tok('unsubscribe')}`)).text(), /<p role="status">/);
});

test('storefront shell: known slug 200, unknown 404', async () => {
  const h = mkHandler();
  assert.equal((await get(h, '/store/demo-shop')).status, 200);
  assert.equal((await get(h, '/store/nope')).status, 404);
  assert.equal((await get(h, '/nothing')).status, 404);
});

test('no cookies: never sets one, never echoes the app session cookie', async () => {
  const h = mkHandler();
  const cookie = { headers: { cookie: 'seshna_session=SYNTHETIC' } };
  const at0 = tok('accept');
  for (const r of [await get(h, `/pay/${tok('pay')}`, cookie), await post(h, `/accept/${at0}`, acceptForm(at0)), await get(h, '/x')]) {
    assert.equal(r.headers.get('set-cookie'), null);
  }
  assert.doesNotMatch(await (await get(h, `/pay/${tok('pay')}`, cookie)).text(), /SYNTHETIC/);
});

test('security headers on every response; engine invisible', async () => {
  const h = mkHandler();
  for (const r of [await get(h, `/pay/${tok('pay')}?lang=en`), await get(h, '/x'), await get(h, '/pay/bad')]) {
    assert.equal(r.headers.get('cache-control'), 'no-store');
    assert.equal(r.headers.get('referrer-policy'), 'same-origin');
    assert.equal(r.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.match(r.headers.get('content-security-policy'), /default-src 'none'/);
    assert.equal(r.headers.get('x-powered-by'), null);
    assert.equal(r.headers.get('server'), null);
    assert.doesNotMatch((await r.text()) + [...r.headers.entries()].join('\n'), /frappe|erpnext|hrms|webshop/i);
  }
});

test('language and direction: Arabic default RTL, English LTR, switch link', async () => {
  const h = mkHandler();
  assert.match(await (await get(h, `/pay/${tok('pay')}`)).text(), /<html lang="ar" dir="rtl">/);
  const en = await (await get(h, `/pay/${tok('pay')}?lang=en`)).text();
  assert.match(en, /<html lang="en" dir="ltr">/);
  assert.match(en, /href="\?lang=ar"/);
  assert.match(await (await get(h, `/pay/${tok('pay')}?lang=zz`)).text(), /dir="rtl"/);
});

test('real browser form flow: GET page, then POST as a same-origin browser would (Origin = our origin, Referrer-Policy same-origin)', async () => {
  const h = mkHandler();
  const t = tok('accept');
  const page = await get(h, `/accept/${t}?lang=en`);
  assert.equal(page.headers.get('referrer-policy'), 'same-origin');
  const html = await page.text();
  assert.match(html, /<meta name="referrer" content="same-origin">/);
  assert.match(html, /Terms of supply/);
  assert.match(html, /Document version: <bdi>v7<\/bdi>/);
  const action = /<form method="post" action="([^"]*)"/.exec(html)[1];
  const v = /name="v" value="([^"]*)"/.exec(html)[1];
  const c = /name="c" value="([^"]*)"/.exec(html)[1];
  const r = await post(h, `/accept/${t}${action}`, { ...form(`v=${v}&c=${c}`), headers: { 'content-type': 'application/x-www-form-urlencoded', origin: 'https://public.test', 'sec-fetch-site': 'same-origin' } });
  assert.equal(r.status, 200);
  // no Origin at all (older browsers): still fine, nothing ambient to abuse
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
});

test('Origin: null (opaque origin, sandboxed frame, no-referrer page) and cross-site fetch metadata are refused', async () => {
  const h = mkHandler();
  for (const headers of [{ origin: 'null' }, { origin: 'null', 'sec-fetch-site': 'same-origin' }, { origin: 'https://public.test', 'sec-fetch-site': 'cross-site' }, { 'sec-fetch-site': 'same-site' }]) {
    assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`, { headers })).status, 403, JSON.stringify(headers));
  }
});

test('pay CSP names only the configured provider hosts (no wildcard) and only on pay routes', async () => {
  const h = mkHandler({ payHosts: ['pay.example.test', 'bad host', '*.evil.test', 'x'] });
  const csp = (r) => r.headers.get('content-security-policy');
  for (const r of [await get(h, `/pay/${tok('pay')}`), await post(h, `/pay/${tok('pay')}`)]) {
    assert.match(csp(r), /form-action 'self' https:\/\/pay\.example\.test;/);
    assert.doesNotMatch(csp(r), /\*|bad host|evil|https:\/\/x/);
  }
  assert.match(csp(await get(h, `/unsubscribe/${tok('unsubscribe')}`)), /form-action 'self';/);
  assert.match(csp(await get(h, `/accept/${tok('accept')}`)), /form-action 'self';/);
  assert.match(csp(await get(h, '/pay/bad')), /form-action 'self' https:\/\/pay\.example\.test;/);
  assert.match(csp(await get(mkHandler({ payHosts: [] }), `/pay/${tok('pay')}`)), /form-action 'self';/);
});

test('language switch is a query-only relative link: never off-site, even for //evil paths', async () => {
  const h = mkHandler();
  for (const p of ['//evil.example', '//evil.example/x', '/\\evil.example', '/nothing']) {
    const r = await h(new Request(`https://public.test${p}`));
    const html = await r.text();
    assert.equal(r.status, 404);
    assert.match(html, /<a href="\?lang=en"/);
    assert.doesNotMatch(html, /href="\/\/|evil/);
  }
});

test('accept: page shows the document and version; POST needs the shown version; a changed document is refused (409)', async () => {
  calls.length = 0;
  const h = mkHandler();
  assert.equal((await post(h, `/accept/${tok('accept')}`)).status, 400); // no version posted
  assert.equal(calls.length, 0);
  const t = tok('accept');
  // a stale but correctly proven version: the port says stale
  const staleHandler = mkHandler({ port: { ...port, accept: async () => ({ status: 'stale' }) } });
  const stale = await post(staleHandler, `/accept/${t}?lang=en`, acceptForm(t));
  assert.equal(stale.status, 409);
  assert.match(await stale.text(), /document changed/);
  const big = await post(h, `/accept/${tok('accept')}`, form(`v=${'a'.repeat(5000)}&c=x`));
  assert.equal(big.status, 400);
  const none = mkHandler({ port: { ...port, acceptDocument: async () => null } });
  assert.equal((await get(none, `/accept/${tok('accept')}`)).status, 400);
});

test('accept: the posted version must carry a confirmation issued by our page for this ref, nonce and version', async () => {
  calls.length = 0;
  const h = mkHandler();
  const t = tok('accept');
  const url = `/accept/${t}`;
  const other = tok('accept'); // same ref, other nonce
  const forged = [
    form('v=v7'), // no proof
    form('v=v7&c='), // empty proof
    form(`v=v7&c=${proof(other)}`), // proof from another link (nonce)
    form(`v=v8&c=${proof(t)}`), // version edited after the page was issued
    form(`v=v7&c=k1.${'A'.repeat(43)}`), // wrong MAC
    form(`v=v7&c=k9.${proof(t).split('.')[1]}`), // unknown key id
  ];
  for (const f of forged) assert.equal((await post(h, url, f)).status, 400);
  assert.equal(calls.length, 0, 'the port is never reached without a valid confirmation');
  assert.equal((await post(h, url, acceptForm(t))).status, 200);
  assert.equal(calls.length, 1);
});

test('the confirmation is bound to the revision the page showed, so a later revision cannot reuse it', async () => {
  const h = mkHandler();
  const t = tok('accept');
  const page = await (await get(h, `/accept/${t}`)).text();
  const c = /name="c" value="([^"]*)"/.exec(page)[1];
  assert.equal(c, proof(t, 'v7'));
  assert.notEqual(c, proof(t, 'v8'));
});

test('read and action budgets are separate: previews and scanners cannot use up the first POST', async () => {
  const h = mkHandler();
  const t = tok('pay');
  const ua = { headers: { 'x-vercel-forwarded-for': '198.51.100.20' } };
  for (let i = 0; i < LIMITS.pay.limit + 5; i++) await get(h, `/pay/${t}`, ua);
  assert.equal((await get(h, `/pay/${t}`, ua)).status, 429, 'reads are limited among themselves');
  const r = await post(h, `/pay/${t}`, { headers: { 'x-vercel-forwarded-for': '198.51.100.21' } });
  assert.equal(r.status, 303, 'a state-changing POST still proceeds');
  const un = tok('unsubscribe');
  for (let i = 0; i < LIMITS.unsubscribe.limit + 5; i++) await get(h, `/unsubscribe/${un}`);
  assert.equal((await post(h, `/unsubscribe/${un}`)).status, 200);
  // HEAD counts as a read
  for (let i = 0; i < LIMITS.pay.limit; i++) await h(new Request(`https://public.test/pay/${t}`, { method: 'HEAD' }));
  assert.equal((await post(h, `/pay/${t}`)).status, 303);
});

test('stylesheets are fetched with no referrer, and a Latin brand name is isolated in Arabic titles and headings', async () => {
  const h = mkHandler();
  const ar = await (await get(h, `/pay/${tok('pay')}?lang=ar`)).text();
  const links = ar.match(/<link rel="stylesheet"[^>]*>/g);
  assert.equal(links.length, 3);
  for (const l of links) assert.match(l, /referrerpolicy="no-referrer"/);
  assert.match(ar, /<title>[^<]*\u2068Seshna\u2069<\/title>/);
  const bad = await (await get(h, '/pay/garbage')).text();
  assert.match(bad, /<h1><bdi>Seshna<\/bdi><\/h1>/);
  assert.match(bad, /<title>\u2068Seshna\u2069<\/title>/);
});

test('pay: `used` means already paid; a payment still being confirmed is `pending`, its own answer that asks the payer to retry later', async () => {
  const used = mkHandler({ port: { ...port, payStart: async () => ({ status: 'used' }) } });
  const paid = await post(used, `/pay/${tok('pay')}?lang=en`);
  assert.equal(paid.status, 409);
  assert.match(await paid.text(), /already paid/);
  const pending = mkHandler({ port: { ...port, payStart: async () => ({ status: 'pending' }) } });
  const r = await post(pending, `/pay/${tok('pay')}?lang=en`);
  assert.equal(r.status, 409);
  assert.equal(r.headers.get('retry-after'), '60');
  const text = await r.text();
  assert.match(text, /being processed/);
  assert.doesNotMatch(text, /already paid|not valid/);
});

test('accept GET: a bad revision from the port answers 503 with no internals, never rejects', async () => {
  const bad = ['', 'v\n7', 'v\u0007', 'x'.repeat(129), 7, null, { toString: () => 'v7' }];
  for (const version of bad) {
    const h = mkHandler({ port: { ...port, acceptDocument: async () => ({ title: 'Terms', version }) } });
    const r = await get(h, `/accept/${tok('accept')}?lang=en`);
    assert.equal(r.status, 503, `status for ${JSON.stringify(version)}`);
    assert.doesNotMatch(await r.text(), /confirmation|Error|stack/);
  }
  // A falsy but non-null document (or a non-object) is a port fault too, not a bad link; only null means "no such document".
  for (const doc of [false, 0, '', undefined, 'Terms', 7]) {
    const h = mkHandler({ port: { ...port, acceptDocument: async () => doc } });
    assert.equal((await get(h, `/accept/${tok('accept')}`)).status, 503, `status for document ${JSON.stringify(doc)}`);
  }
  for (const version of ['\ud800', 'a\udc00', '\ud800x']) {
    const h = mkHandler({ port: { ...port, acceptDocument: async () => ({ title: 'Terms', version }) } });
    assert.equal((await get(h, `/accept/${tok('accept')}`)).status, 503, `status for ${JSON.stringify(version)}`);
  }
  const none = mkHandler({ port: { ...port, acceptDocument: async () => null } });
  assert.equal((await get(none, `/accept/${tok('accept')}`)).status, 400);
  const ok = mkHandler({ port: { ...port, acceptDocument: async () => ({ title: 'Terms', version: 'x'.repeat(128) }) } });
  assert.equal((await get(ok, `/accept/${tok('accept')}`)).status, 200);
});

test('WEB-056: a pay key rotation (old pay key removed) leaves an old unsubscribe link working', async () => {
  const oldUnsub = tok('unsubscribe');
  const oldPay = tok('pay');
  const rotated = { ...keys, pay: { active: 'k2', secrets: { k2: 'q'.repeat(43) } } };
  const h = mkHandler({ keys: rotated });
  assert.equal((await post(h, `/unsubscribe/${oldUnsub}`)).status, 200);
  assert.equal((await get(h, `/pay/${oldPay}`)).status, 400); // after the 14-day overlap the old pay key is gone
});

test('WEB-056: one secret reused across purposes is a misconfiguration (every route 503)', async () => {
  const shared = { ...keys, unsubscribe: { active: 'k1', secrets: { k1: 'p'.repeat(43) } } };
  assert.equal((await post(mkHandler({ keys: shared }), `/unsubscribe/${tok('unsubscribe')}`)).status, 503);
});
