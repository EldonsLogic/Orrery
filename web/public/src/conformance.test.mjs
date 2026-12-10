// WEB-057: the port conformance suite passes on the fixture port and fails on a mutated fixture for each rule.
// The run against the real gateway adapter is WEB-061 (it imports the same suite, see README).
import assert from 'node:assert/strict';
import test from 'node:test';
import { setTimeout as sleep } from 'node:timers/promises';
import { CHECKS, assertConformance, runConformance } from './conformance.mjs';
import { createFixtureHarness } from './fixture-port.mjs';

const failedIds = async (createHarness) => (await runConformance(createHarness)).filter((r) => !r.ok).map((r) => r.id);

test('every rule has a check, and the fixture port passes them all', async () => {
  assert.deepEqual(CHECKS.map((c) => c.id).sort(), [
    'accept-records-proven-revision', 'accept-refuses-stale-revision', 'pay-idempotent-until-paid', 'pay-redirect-belongs-to-invoice',
    'pay-used-only-when-paid', 'revoked-after-use-refused', 'revoked-refs-refused', 'single-use-keyed-on-ref-and-nonce',
    'single-use-repeat-is-used', 'single-use-under-concurrent-calls', 'storefront-lookup', 'unknown-and-wrong-kind-refs-refused',
    'unsubscribe-takes-effect', 'unsubscribe-unknown-alerted',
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
  ['time not recorded', 'accept-records-proven-revision', (h, base) => {
    h.port.accept = async (ref, nonce, ev) => base.accept(ref, nonce, { ...ev, at: '2000-01-01T00:00:00.000Z' });
  }],
  ['locale not recorded', 'accept-records-proven-revision', (h, base) => {
    h.port.accept = async (ref, nonce, ev) => base.accept(ref, nonce, { ...ev, locale: 'ar' });
  }],
  ['payStart starts a checkout for a ref it never had', 'unknown-and-wrong-kind-refs-refused', (h, base) => {
    h.port.payStart = async (ref, nonce) => { const r = await base.payStart(ref, nonce); return r.status === 'unknown' ? { status: 'ok', redirectUrl: `https://pay.example.test/checkout/${ref}` } : r; };
  }],
  ['accept falls back to a default document for a ref it never had', 'unknown-and-wrong-kind-refs-refused', (h, base) => {
    h.port.acceptDocument = async (ref) => (await base.acceptDocument(ref)) ?? { title: 'Default terms', version: 'rev-1' };
    h.port.accept = async (ref, nonce, ev) => { const r = await base.accept(ref, nonce, ev); return r.status === 'unknown' ? { status: 'ok' } : r; };
  }],
  ['one record table for every kind (an invoice ref can be accepted)', 'unknown-and-wrong-kind-refs-refused', (h) => {
    const invoice = h.seed.invoice;
    h.seed.invoice = (ref, state) => { invoice(ref, state); h.seed.document(ref, 'rev-1'); };
  }],
  ['single use checked, then written after an await', 'single-use-under-concurrent-calls', (h, base) => {
    const racy = (fn) => { const done = new Set(); return async (ref, nonce, ...rest) => {
      const k = `${ref}|${nonce}`; if (done.has(k)) return { status: 'used' }; await sleep(1); done.add(k); return fn(ref, freshNonce(), ...rest);
    }; };
    h.port.unsubscribe = racy(base.unsubscribe);
    h.port.accept = racy(base.accept);
  }],
  ['revocation checked once, then cached', 'revoked-after-use-refused', (h, base) => {
    const seen = new Set(); const revoke = h.seed.revoke;
    const remember = (fn) => async (ref, ...rest) => { const r = await fn(ref, ...rest); if (r && r.status !== 'unknown') seen.add(ref); return r; };
    for (const op of ['payStart', 'unsubscribe', 'acceptDocument', 'accept']) h.port[op] = remember(base[op]);
    h.seed.revoke = (ref) => { if (!seen.has(ref)) revoke(ref); };
  }],
  ['a revoked accept answers unknown but still records', 'revoked-refs-refused', (h, base) => {
    const revoked = new Set();
    h.seed.revoke = (ref) => { revoked.add(ref); };
    const gate = (fn, refused) => async (ref, ...rest) => { const r = await fn(ref, ...rest); return revoked.has(ref) ? refused : r; };
    h.port.payStart = gate(base.payStart, { status: 'unknown' });
    h.port.unsubscribe = gate(base.unsubscribe, { status: 'unknown' });
    h.port.acceptDocument = gate(base.acceptDocument, null);
    h.port.accept = gate(base.accept, { status: 'unknown' });
  }],
  ['payStart keys the provider session on the nonce only', 'pay-redirect-belongs-to-invoice', (h, base) => {
    const byNonce = new Map();
    h.port.payStart = async (ref, nonce) => { const r = await base.payStart(ref, nonce); if (r.status !== 'ok') return r; if (!byNonce.has(nonce)) byNonce.set(nonce, r); return byNonce.get(nonce); };
  }],
  ['unsubscribe answers ok and changes nothing', 'unsubscribe-takes-effect', (h, base) => {
    h.port.unsubscribe = async (ref, nonce) => { const r = await base.unsubscribe(ref, nonce); if (r.status === 'ok') await h.seed.contact(ref); return r; };
  }],
  ['no storefront lookup', 'storefront-lookup', (h) => { delete h.port.storefront; }],
  ['storefront answers every slug', 'storefront-lookup', (h) => { h.port.storefront = async (slug) => ({ slug }); }],
  ['a link seen live keeps answering used after revocation', 'revoked-after-use-refused', (h, base) => {
    const live = new Set();
    const remember = (fn) => async (ref, nonce, ...rest) => {
      const k = `${ref}|${nonce}`; const r = await fn(ref, nonce, ...rest);
      if (r.status !== 'unknown') { live.add(k); return r; }
      return live.has(k) ? { status: 'used' } : r;
    };
    h.port.unsubscribe = remember(base.unsubscribe);
    h.port.accept = remember(base.accept);
  }],
  ['revocation ignored for a link that was refused as stale', 'revoked-after-use-refused', (h, base) => {
    const stale = new Set(); const revoke = h.seed.revoke;
    h.port.accept = async (ref, nonce, ev) => { const r = await base.accept(ref, nonce, ev); if (r.status === 'stale') stale.add(ref); return r; };
    h.seed.revoke = (ref) => { if (!stale.has(ref)) revoke(ref); };
  }],
  ['a refused wrong-kind call still changes that ref', 'unknown-and-wrong-kind-refs-refused', (h, base) => {
    h.port.payStart = async (ref, nonce) => { const r = await base.payStart(ref, nonce); if (r.status === 'unknown') await base.unsubscribe(ref, freshNonce()); return r; };
  }],
  ['a revoked unsubscribe is not alerted', 'unsubscribe-unknown-alerted', (h) => {
    const revoked = new Set(); const revoke = h.seed.revoke; const alerts = h.alerts;
    h.seed.revoke = (ref) => { revoked.add(ref); revoke(ref); };
    h.alerts = async () => (await alerts()).filter((a) => !revoked.has(a?.ref));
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
  assert.deepEqual((await failedIds(asyncSeeds(mutate(MUTATIONS[0][2])))).sort(), [
    'revoked-after-use-refused', 'revoked-refs-refused', 'unsubscribe-takes-effect', 'unsubscribe-unknown-alerted',
  ]);
});

test('the checks cannot be swapped out at run time', () => {
  assert.throws(() => { CHECKS[0].run = async () => {}; }, TypeError);
  assert.throws(() => { CHECKS.push({}); }, TypeError);
});

test('assertConformance passes on the fixture port and throws naming every failed check', async () => {
  assert.equal((await assertConformance(createFixtureHarness)).length, CHECKS.length);
  await assert.rejects(assertConformance(mutate(MUTATIONS[0][2])), /revoked-refs-refused/);
});

test('a check that throws outside an assertion is reported as a failure, not a crash', async () => {
  const ids = await failedIds(() => ({ port: {}, seed: {}, alerts: () => [], acceptance: () => null, subscribed: () => false, checkout: () => null }));
  assert.equal(ids.length, CHECKS.length);
});
