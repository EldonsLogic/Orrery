import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler } from './handler.mjs';
import { check, isFull, LIMITS, memoryStore } from './ratelimit.mjs';
import { restStore, storeFromEnv } from './sharedstore.mjs';
import { signToken } from './tokens.mjs';

const SECRET = 'k'.repeat(43);
const okJson = (body) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

/** Fake REST endpoint: a Map behind the pipeline wire format, recording every request it saw. */
function fakeRedis() {
  const db = new Map();
  const seen = [];
  const fetch = async (url, init) => {
    seen.push({ url, init });
    const cmds = JSON.parse(init.body);
    return okJson(cmds.map(([op, k, ...a]) => {
      if (op === 'SET') { if (db.has(k)) return { result: null }; db.set(k, Number(a[0])); return { result: 'OK' }; }
      if (op === 'INCR') { db.set(k, (db.get(k) ?? 0) + 1); return { result: db.get(k) }; }
      if (op === 'GET') return { result: db.has(k) ? String(db.get(k)) : null };
      return { error: 'ERR unknown command' };
    }));
  };
  return { db, seen, fetch };
}
const mk = (over = {}) => restStore({ url: 'https://rl.example.test', token: 'dummy-test-token', keySecret: SECRET, ...over });

test('rest store counts per window through the pipeline endpoint, with expiry and bearer auth', async () => {
  const r = fakeRedis();
  const s = mk({ fetch: r.fetch });
  const now = () => 9_000_000;
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await check(s, 'pay', '203.0.113.9', now)).allowed, true);
  assert.equal((await check(s, 'pay', '203.0.113.9', now)).allowed, false);
  assert.equal((await check(s, 'pay', '198.51.100.1', now)).allowed, true);
  const { url, init } = r.seen[0];
  assert.equal(url, 'https://rl.example.test/pipeline');
  assert.equal(init.method, 'POST');
  assert.equal(init.headers.authorization, 'Bearer dummy-test-token');
  assert.equal(init.redirect, 'error');
  assert.ok(init.signal);
  const cmds = JSON.parse(init.body);
  assert.deepEqual(cmds.map((c) => c[0]), ['SET', 'INCR']);
  assert.deepEqual(cmds[0].slice(2), ['0', 'EX', String(2 * LIMITS.pay.windowSeconds), 'NX']);
});

test('isFull reads through GET; a missing key is zero', async () => {
  const s = mk({ fetch: fakeRedis().fetch });
  const now = () => 9_000_000;
  assert.equal((await isFull(s, 'invalid', 'c', now)).full, false);
  for (let i = 0; i < LIMITS.invalid.limit; i++) await check(s, 'invalid', 'c', now);
  assert.equal((await isFull(s, 'invalid', 'c', now)).full, true);
});

test('keys leave the process only as keyed hashes: no address, ref or bucket name in the request', async () => {
  const r = fakeRedis();
  const s = mk({ fetch: r.fetch });
  await check(s, 'pay', '203.0.113.9', () => 9_000_000);
  await check(s, 'payRead', 'ref:ref_synth_0001', () => 9_000_000);
  for (const { init } of r.seen) assert.doesNotMatch(init.body, /203\.0\.113|ref_synth|pay/);
  const other = fakeRedis();
  await check(mk({ fetch: other.fetch, keySecret: 'z'.repeat(43) }), 'pay', '203.0.113.9', () => 9_000_000);
  assert.notDeepEqual([...other.db.keys()], [...r.db.keys()]);
});

test('rest store refuses bad config and throws on every bad reply (so the handler failure modes apply)', async () => {
  assert.throws(() => mk({ url: 'http://rl.example.test' }));
  assert.throws(() => mk({ url: 'https://u:p@rl.example.test' }));
  assert.throws(() => mk({ token: '' }));
  assert.throws(() => mk({ keySecret: 'short' }));
  const replies = [
    async () => new Response('no', { status: 500 }),
    async () => okJson({ result: 1 }),
    async () => okJson([{ result: 'OK' }]),
    async () => okJson([{ result: 'OK' }, { error: 'ERR' }]),
    async () => okJson([{ result: 'OK' }, { result: 'seven' }]),
    async () => okJson([{ result: 'OK' }, { result: -1 }]),
    async () => new Response('not json', { status: 200 }),
    async () => { throw new Error('network'); },
  ];
  for (const fetch of replies) await assert.rejects(() => check(mk({ fetch }), 'pay', 'c', () => 9_000_000));
  await assert.rejects(() => isFull(mk({ fetch: async () => okJson([{ result: 'x' }]) }), 'invalid', 'c', () => 9_000_000));
});

test('check and isFull refuse a store count that is not a whole number', async () => {
  for (const n of [undefined, null, NaN, -1, 1.5, '3', {}]) {
    const s = { hit: async () => n, get: async () => n };
    await assert.rejects(() => check(s, 'pay', 'c'));
    await assert.rejects(() => isFull(s, 'invalid', 'c'));
  }
});

test('storeFromEnv: unset keeps memory (null), complete gives a rest store, partial or invalid gives a store that always fails', async () => {
  const logs = [];
  const logger = { error: (m) => logs.push(m) };
  assert.equal(storeFromEnv({}, logger), null);
  assert.equal(logs.length, 0);
  const full = { PUBLIC_RATE_LIMIT_STORE_URL: 'https://rl.example.test', PUBLIC_RATE_LIMIT_STORE_TOKEN: 't', PUBLIC_RATE_LIMIT_KEY_SECRET: SECRET };
  assert.equal(typeof storeFromEnv(full, logger).hit, 'function');
  for (const bad of [{ PUBLIC_RATE_LIMIT_STORE_URL: 'https://rl.example.test' }, { ...full, PUBLIC_RATE_LIMIT_KEY_SECRET: 'short' }, { ...full, PUBLIC_RATE_LIMIT_STORE_URL: 'http://x.test' }]) {
    const s = storeFromEnv(bad, logger);
    await assert.rejects(() => s.hit('k', 1, 60));
    await assert.rejects(() => s.get('k', 1));
  }
  assert.equal(logs.length, 3);
  for (const l of logs) { assert.match(l, /^public_pages_rate_limit_store_misconfigured/); assert.doesNotMatch(l, /rl\.example|short|k{20}/); }
});

// Handler failure modes with the store down (thrown, hanging or garbage): pay, accept, storefront 503; unsubscribe never blocked.
const keys = { pay: { active: 'k1', secrets: { k1: 'p'.repeat(40) } }, accept: { active: 'k1', secrets: { k1: 'a'.repeat(40) } }, unsubscribe: { active: 'k1', secrets: { k1: 'u'.repeat(40) } } };
const now = () => Date.UTC(2030, 0, 1);
const port = {
  async payStart() { return { status: 'ok', redirectUrl: 'https://pay.example.test/c' }; },
  async unsubscribe() { return { status: 'ok' }; },
  async acceptDocument() { return { title: 'Terms', version: 'v7' }; },
  async accept() { return { status: 'ok' }; },
  async storefront() { return { slug: 'demo-shop' }; },
};
const tok = (purpose) => signToken(keys, { purpose, ref: 'ref_synth_0001', ttlSeconds: 3600, now });
const req = (h, path, method = 'GET') => h(new Request(`https://public.test${path}`, { method }));
const downStores = {
  throws: { hit: async () => { throw new Error('down'); }, get: async () => { throw new Error('down'); } },
  hangs: { hit: () => new Promise(() => {}), get: () => new Promise(() => {}) },
  garbage: { hit: async () => undefined, get: async () => NaN },
};

for (const [name, store] of Object.entries(downStores)) {
  test(`store ${name}: pay, accept and storefront answer 503; unsubscribe answers 200 (valid) or 400 (bad token)`, async () => {
    const logs = [];
    const h = createHandler({ keys, port, payHosts: ['pay.example.test'], store, now, storeTimeoutMs: 20, logger: { error: (m) => logs.push(m) } });
    assert.equal((await req(h, `/pay/${tok('pay')}`)).status, 503);
    assert.equal((await req(h, `/pay/${tok('pay')}`, 'POST')).status, 503);
    assert.equal((await req(h, `/accept/${tok('accept')}`)).status, 503);
    assert.equal((await req(h, '/store/demo-shop')).status, 503);
    assert.equal((await req(h, `/unsubscribe/${tok('unsubscribe')}`)).status, 200);
    assert.equal((await req(h, `/unsubscribe/${tok('unsubscribe')}`, 'POST')).status, 200);
    assert.equal((await req(h, '/unsubscribe/garbage')).status, 400);
    // alarm: a stable event name at error level, at most once a minute per instance, never the raw error
    assert.equal(logs.length, 1);
    assert.equal(logs[0], 'public_pages_rate_limit_store_error');
  });
}

test('missing client address in production: error-level event, repeated at most once a minute', async () => {
  let t = now();
  const logs = [];
  const h = createHandler({ keys, port, store: memoryStore(), now: () => t, production: true, logger: { error: (m) => logs.push(m) } });
  for (let i = 0; i < 3; i++) await req(h, '/x');
  assert.deepEqual(logs, ['public_pages_client_address_missing']);
  t += 61_000;
  await req(h, '/x');
  assert.equal(logs.length, 2);
  const quiet = [];
  await req(createHandler({ keys, port, store: memoryStore(), now, logger: { error: (m) => quiet.push(m) } }), '/x');
  assert.equal(quiet.length, 0);
});
