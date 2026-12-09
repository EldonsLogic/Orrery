import assert from 'node:assert/strict';
import test from 'node:test';
import { check, clientId, isFull, LIMITS, memoryStore } from './ratelimit.mjs';

test('allows up to the limit then blocks, then resets next window', async () => {
  const s = memoryStore();
  let t = 1_000_000_000_000;
  const now = () => t;
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await check(s, 'pay', '1.2.3.4', now)).allowed, true);
  const blocked = await check(s, 'pay', '1.2.3.4', now);
  assert.equal(blocked.allowed, false);
  assert.ok(blocked.retryAfter >= 1 && blocked.retryAfter <= 60);
  assert.equal((await check(s, 'pay', '5.6.7.8', now)).allowed, true);
  t += 61_000;
  assert.equal((await check(s, 'pay', '1.2.3.4', now)).allowed, true);
});

test('unknown bucket throws; client id ignores junk headers', async () => {
  await assert.rejects(() => check(memoryStore(), 'nope', 'x'));
  const r = (v) => new Request('https://x.test/', { headers: v ? { 'x-vercel-forwarded-for': v } : {} });
  assert.equal(clientId(r('203.0.113.9, 10.0.0.1')), '203.0.113.9');
  assert.equal(clientId(r('<script>')), 'unknown');
  assert.equal(clientId(r(null)), 'unknown');
});

test('x-forwarded-for is not trusted', () => {
  assert.equal(clientId(new Request('https://x.test/', { headers: { 'x-forwarded-for': '203.0.113.9' } })), 'unknown');
});

test('a full store evicts the oldest entries and never refuses new clients; per-key limits still hold', async () => {
  const s = memoryStore(100);
  const now = () => 5_000_000;
  let denied = 0;
  for (let i = 0; i < 1000; i++) if (!(await check(s, 'store', `c${i}`, now)).allowed) denied++;
  assert.equal(denied, 0);
  assert.ok(s.size() <= 100);
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await check(s, 'pay', 'victim', now)).allowed, true);
  assert.equal((await check(s, 'pay', 'victim', now)).allowed, false);
});

test('IPv6 clients share one bucket per /64; IPv4-mapped counts as IPv4; junk is unknown', async () => {
  const r = (v) => new Request('https://x.test/', { headers: { 'x-vercel-forwarded-for': v } });
  const a = clientId(r('2001:db8:1:2:aaaa:bbbb:cccc:dddd'));
  assert.equal(a, clientId(r('2001:DB8:1:2::1')));
  assert.equal(a, clientId(r('2001:db8:1:2:0:0:0:9')));
  assert.notEqual(a, clientId(r('2001:db8:1:3::1')));
  assert.equal(clientId(r('::ffff:203.0.113.9')), '203.0.113.9');
  assert.equal(clientId(r('::ffff:cb00:7109')), '203.0.113.9');
  assert.equal(clientId(r('1:2:3:4:5:6:7:8:9')), 'unknown');
  assert.equal(clientId(r('1::2::3')), 'unknown');
  assert.equal(clientId(r('999.1.1.1')), 'unknown');
  const s = memoryStore();
  for (let i = 0; i < LIMITS.pay.limit; i++) await check(s, 'pay', clientId(r(`2001:db8:1:2::${i + 1}`)));
  assert.equal((await check(s, 'pay', clientId(r('2001:db8:1:2:f::1')))).allowed, false);
});

test('isFull counts nothing and reports full only once the limit is reached; an async store works', async () => {
  const s = memoryStore();
  const now = () => 7_000_000;
  assert.equal((await isFull(s, 'invalid', 'c', now)).full, false);
  for (let i = 0; i < LIMITS.invalid.limit; i++) await check(s, 'invalid', 'c', now);
  const f = await isFull(s, 'invalid', 'c', now);
  assert.equal(f.full, true);
  assert.ok(f.retryAfter >= 1);
  const m = new Map();
  const asyncStore = { hit: async (k, w) => { const n = (m.get(`${k}|${w}`) ?? 0) + 1; m.set(`${k}|${w}`, n); return n; }, get: async (k, w) => m.get(`${k}|${w}`) ?? 0 };
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal((await check(asyncStore, 'pay', 'x', now)).allowed, true);
  assert.equal((await check(asyncStore, 'pay', 'x', now)).allowed, false);
});
