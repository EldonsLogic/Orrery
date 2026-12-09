// WEB-057: the port conformance suite passes on the fixture port and fails on a mutated fixture for each rule.
// The run against the real gateway adapter is WEB-061 (it imports the same suite, see README).
import assert from 'node:assert/strict';
import test from 'node:test';
import { setTimeout as sleep } from 'node:timers/promises';
import { CHECKS, runConformance } from './conformance.mjs';
import { createFixtureHarness } from './fixture-port.mjs';

const failedIds = async (createHarness) => (await runConformance(createHarness)).filter((r) => !r.ok).map((r) => r.id);

test('every rule has a check, and the fixture port passes them all', async () => {
  assert.deepEqual(CHECKS.map((c) => c.id).sort(), [
    'accept-records-proven-revision', 'accept-refuses-stale-revision', 'pay-idempotent-until-paid', 'pay-used-only-when-paid',
    'revoked-refs-refused', 'single-use-keyed-on-ref-and-nonce', 'single-use-repeat-is-used', 'unsubscribe-unknown-alerted',
  ]);
  const results = await runConformance(createFixtureHarness);
  assert.deepEqual(results.filter((r) => !r.ok), []);
});

// Each mutation wraps a fresh fixture harness and breaks one rule the way a real adapter might.
const mutate = (change) => async () => { const h = createFixtureHarness(); change(h, { ...h.port }); return h; };
const freshNonce = () => `m${Math.random().toString(36).slice(2, 13).padEnd(11, '0')}`;

const MUTATIONS = [
  ['revocation ignored', 'revoked-refs-refused', (h) => { h.seed.revoke = () => {}; }],
  ['no single use (every call looks new)', 'single-use-repeat-is-used', (h, base) => {
    h.port.unsubscribe = (ref) => base.unsubscribe(ref, freshNonce());
    h.port.accept = (ref, _n, ev) => base.accept(ref, freshNonce(), ev);
  }],
  ['single use keyed on the ref only', 'single-use-keyed-on-ref-and-nonce', (h, base) => {
    h.port.unsubscribe = (ref) => base.unsubscribe(ref, 'samenonce000');
    h.port.accept = (ref, _n, ev) => base.accept(ref, 'samenonce000', ev);
  }],
  ['single use keyed on the nonce only', 'single-use-keyed-on-ref-and-nonce', (h, base) => {
    const seen = new Set();
    const once = (fn) => async (ref, nonce, ...rest) => { if (seen.has(nonce)) return { status: 'used' }; seen.add(nonce); return fn(ref, nonce, ...rest); };
    h.port.unsubscribe = once(base.unsubscribe);
    h.port.accept = once(base.accept);
  }],
  ['payStart locks the payer out on a repeat call', 'pay-idempotent-until-paid', (h, base) => {
    const seen = new Set();
    h.port.payStart = async (ref, nonce) => { const k = `${ref}|${nonce}`; if (seen.has(k)) return { status: 'used' }; seen.add(k); return base.payStart(ref, nonce); };
  }],
  ['payStart says used for a payment still being confirmed', 'pay-used-only-when-paid', (h, base) => {
    h.port.payStart = async (ref, nonce) => { const r = await base.payStart(ref, nonce); return r.status === 'pending' ? { status: 'used' } : r; };
  }],
  ['unknown unsubscribe not alerted', 'unsubscribe-unknown-alerted', (h) => { h.alerts = () => []; }],
  ['stale revision accepted', 'accept-refuses-stale-revision', (h, base) => {
    h.port.accept = async (ref, nonce, ev) => { const r = await base.accept(ref, nonce, ev); return r.status === 'stale' ? { status: 'ok' } : r; };
  }],
  ['payStart replays a cached checkout after the invoice is paid', 'pay-used-only-when-paid', (h, base) => {
    const cache = new Map();
    h.port.payStart = async (ref, nonce) => { if (cache.has(ref)) return cache.get(ref); const r = await base.payStart(ref, nonce); if (r.status === 'ok') cache.set(ref, r); return r; };
  }],
  ['a stale refusal burns the link', 'accept-refuses-stale-revision', (h, base) => {
    const burned = new Set();
    h.port.accept = async (ref, nonce, ev) => { const k = `${ref}|${nonce}`; if (burned.has(k)) return { status: 'used' }; const r = await base.accept(ref, nonce, ev); if (r.status === 'stale') burned.add(k); return r; };
  }],
  ['a later acceptance overwrites the earlier record', 'single-use-keyed-on-ref-and-nonce', (h, base) => {
    const latest = new Map();
    h.port.accept = async (ref, nonce, ev) => { const r = await base.accept(ref, nonce, ev); if (r.status === 'ok') latest.set(ref, ev); return r; };
    h.acceptance = (ref) => latest.get(ref) ?? null;
  }],
  ['revision not recorded', 'accept-records-proven-revision', (h, base) => {
    h.port.accept = async (ref, nonce, ev) => { const r = await base.accept(ref, nonce, ev); const rec = h.acceptance(ref, nonce); if (rec) delete rec.docVersion; return r; };
  }],
];

for (const [name, rule, change] of MUTATIONS) {
  test(`mutated fixture fails: ${name}`, async () => {
    assert.ok((await failedIds(mutate(change))).includes(rule), `${rule} should fail`);
  });
}

// A real adapter seeds a store, so its seed calls are async: the suite must wait for them.
const asyncSeeds = (createHarness) => async () => {
  const h = await createHarness();
  const seed = Object.fromEntries(Object.entries(h.seed).map(([name, fn]) => [name, async (...args) => {
    await sleep(2);
    fn(...args);
  }]));
  return { ...h, seed };
};

test('a harness with async seeds passes, and still catches ignored revocation', async () => {
  assert.deepEqual(await failedIds(asyncSeeds(createFixtureHarness)), []);
  assert.deepEqual(await failedIds(asyncSeeds(mutate(MUTATIONS[0][2]))), ['revoked-refs-refused']);
});

test('a check that throws outside an assertion is reported as a failure, not a crash', async () => {
  const ids = await failedIds(() => ({ port: {}, seed: {}, alerts: () => [], acceptance: () => null }));
  assert.equal(ids.length, CHECKS.length);
});
