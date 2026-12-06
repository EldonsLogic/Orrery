import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler } from './handler.mjs';
import { LIMITS, memoryStore } from './ratelimit.mjs';
import { signToken } from './tokens.mjs';

const keys = { active: 'k1', secrets: { k1: 'c'.repeat(40) } };
const T0 = Date.UTC(2030, 0, 1);
let nowMs = T0;
const now = () => nowMs;
const calls = [];
const port = {
  async payStart(ref) { calls.push(['pay', ref]); return { status: 'ok', redirectUrl: 'https://pay.example.test/checkout/abc' }; },
  async unsubscribe(ref) { calls.push(['unsub', ref]); return { status: 'ok' }; },
  async accept(ref, nonce, ev) { calls.push(['accept', ref, ev.at]); return { status: 'ok' }; },
  async storefront(slug) { return slug === 'demo-shop' ? { slug } : null; },
};
const mkHandler = (over = {}) => createHandler({ keys, port, payHosts: ['pay.example.test'], store: memoryStore(), now, ...over });
const tok = (purpose, ttl = 3600) => signToken(keys, { purpose, ref: 'ref_synth_0001', ttlSeconds: ttl, now });
const get = (h, path, init = {}) => h(new Request(`https://public.test${path}`, init));
const post = (h, path, init = {}) => h(new Request(`https://public.test${path}`, { method: 'POST', ...init }));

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
  assert.equal((await post(h, `/accept/${tok('accept')}`)).status, 200);
  assert.deepEqual(calls.map((c) => c[0]), ['unsub', 'accept']);
  assert.equal(calls[1][2], new Date(T0).toISOString());
});

test('pay: POST redirects 303 only to an allow-listed https host', async () => {
  const r = await post(mkHandler(), `/pay/${tok('pay')}`);
  assert.equal(r.status, 303);
  assert.equal(r.headers.get('location'), 'https://pay.example.test/checkout/abc');
  for (const redirectUrl of ['javascript:alert(1)', 'https://evil.test/x', 'https://pay.example.test@evil.test/x']) {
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

test('used refs: pay and accept refuse, unsubscribe stays idempotent', async () => {
  const used = { ...port, payStart: async () => ({ status: 'used' }), accept: async () => ({ status: 'used' }), unsubscribe: async () => ({ status: 'used' }) };
  const h = mkHandler({ port: used });
  assert.equal((await post(h, `/pay/${tok('pay')}`)).status, 400);
  assert.equal((await post(h, `/accept/${tok('accept')}`)).status, 400);
  assert.equal((await post(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
});

test('cross-site POST is refused (Origin or Sec-Fetch-Site); other methods are 405', async () => {
  const h = mkHandler();
  assert.equal((await post(h, `/accept/${tok('accept')}`, { headers: { origin: 'https://evil.test' } })).status, 403);
  assert.equal((await post(h, `/accept/${tok('accept')}`, { headers: { 'sec-fetch-site': 'cross-site' } })).status, 403);
  assert.equal((await post(h, `/accept/${tok('accept')}`, { headers: { origin: 'https://public.test' } })).status, 200);
  assert.equal((await get(h, '/pay/x', { method: 'DELETE' })).status, 405);
});

test('rate limit: 429 with Retry-After after the limit, per client', async () => {
  const h = mkHandler();
  const t = tok('pay');
  const hdr = { headers: { 'x-vercel-forwarded-for': '198.51.100.7' } };
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await get(h, `/pay/${t}`, hdr)).status, 200);
  const r = await get(h, `/pay/${t}`, hdr);
  assert.equal(r.status, 429);
  assert.ok(Number(r.headers.get('retry-after')) > 0);
  assert.equal((await get(h, `/pay/${t}`, { headers: { 'x-vercel-forwarded-for': '198.51.100.8' } })).status, 200);
});

test('guessing tokens trips the invalid-token limit', async () => {
  const h = mkHandler();
  const hdr = { headers: { 'x-vercel-forwarded-for': '198.51.100.9' } };
  let last;
  for (let i = 0; i < LIMITS.invalid.limit + 1; i++) last = await get(h, `/pay/bad${i}`, hdr);
  assert.equal(last.status, 429);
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
  for (const r of [await get(h, `/pay/${tok('pay')}`, cookie), await post(h, `/accept/${tok('accept')}`), await get(h, '/x')]) {
    assert.equal(r.headers.get('set-cookie'), null);
  }
  assert.doesNotMatch(await (await get(h, `/pay/${tok('pay')}`, cookie)).text(), /SYNTHETIC/);
});

test('security headers on every response; engine invisible', async () => {
  const h = mkHandler();
  for (const r of [await get(h, `/pay/${tok('pay')}?lang=en`), await get(h, '/x'), await get(h, '/pay/bad')]) {
    assert.equal(r.headers.get('cache-control'), 'no-store');
    assert.equal(r.headers.get('referrer-policy'), 'no-referrer');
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
  assert.match(en, /href="\/pay\/[^"]+\?lang=ar"/);
  assert.match(await (await get(h, `/pay/${tok('pay')}?lang=zz`)).text(), /dir="rtl"/);
});
