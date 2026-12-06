import assert from 'node:assert/strict';
import test from 'node:test';
import { check, clientId, LIMITS, memoryStore } from './ratelimit.mjs';

test('allows up to the limit then blocks, then resets next window', () => {
  const s = memoryStore();
  let t = 1_000_000_000_000;
  const now = () => t;
  for (let i = 0; i < LIMITS.pay.limit; i++) assert.equal(check(s, 'pay', '1.2.3.4', now).allowed, true);
  const blocked = check(s, 'pay', '1.2.3.4', now);
  assert.equal(blocked.allowed, false);
  assert.ok(blocked.retryAfter >= 1 && blocked.retryAfter <= 60);
  assert.equal(check(s, 'pay', '5.6.7.8', now).allowed, true);
  t += 61_000;
  assert.equal(check(s, 'pay', '1.2.3.4', now).allowed, true);
});

test('unknown bucket throws; client id ignores junk headers', () => {
  assert.throws(() => check(memoryStore(), 'nope', 'x'));
  const r = (v) => new Request('https://x.test/', { headers: v ? { 'x-vercel-forwarded-for': v } : {} });
  assert.equal(clientId(r('203.0.113.9, 10.0.0.1')), '203.0.113.9');
  assert.equal(clientId(r('<script>')), 'unknown');
  assert.equal(clientId(r(null)), 'unknown');
});

test('x-forwarded-for is not trusted; the store refuses instead of growing without bound', () => {
  assert.equal(clientId(new Request('https://x.test/', { headers: { 'x-forwarded-for': '203.0.113.9' } })), 'unknown');
  const s = memoryStore();
  let denied = 0;
  for (let i = 0; i < 10050; i++) if (!check(s, 'store', `c${i}`, () => 5_000_000).allowed) denied++;
  assert.ok(denied > 0);
});
