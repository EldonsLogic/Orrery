// Port conformance suite for the public pages (WEB-057). Exported so any port adapter can run it unchanged:
// the fixture port here (conformance.test.mjs) and the gateway adapter (WEB-061).
// A harness is { port, seed, alerts, acceptance, subscribed, checkout } as described in fixture-port.mjs; each check gets a
// fresh one over a fresh store (checks reuse the same synthetic refs for different kinds).
// Every seed call is awaited, so a harness backed by a real store may seed asynchronously.
// Refs and nonces are synthetic and follow the token formats (ref 8-64 chars, nonce 12 chars).
import assert from 'node:assert/strict';

const REF = (n) => `ref_conformance_${String(n).padStart(4, '0')}`;
const N1 = 'nonceAAAAAA1';
const N2 = 'nonceBBBBBB2';
const AT = '2030-01-01T00:00:00.000Z';
const ev = (docVersion, locale = 'ar') => ({ at: AT, docVersion, locale });
const status = async (p) => (await p)?.status;

// Every operation on a ref that must be refused: unknown, nothing shown, nothing recorded.
async function refusedEverywhere({ port, acceptance }, { pay, unsub, acc }, nonce, why) {
  assert.equal(await status(port.payStart(pay, nonce)), 'unknown', `payStart ${why}`);
  assert.equal(await status(port.unsubscribe(unsub, nonce)), 'unknown', `unsubscribe ${why}`);
  assert.equal(await port.acceptDocument(acc), null, `acceptDocument ${why}`);
  assert.equal(await status(port.accept(acc, nonce, ev('rev-1'))), 'unknown', `accept ${why}`);
  assert.equal(await acceptance(acc, nonce), null, `nothing recorded by accept ${why}`);
}

const CHECK_LIST = [
  {
    id: 'revoked-refs-refused',
    rule: 'A revoked ref is refused by every operation, even with a valid token, and a refused accept records nothing.',
    async run(h) {
      const refs = { pay: REF(1), unsub: REF(2), acc: REF(3) };
      await h.seed.invoice(refs.pay, 'open'); await h.seed.contact(refs.unsub); await h.seed.document(refs.acc, 'rev-1');
      for (const ref of Object.values(refs)) await h.seed.revoke(ref);
      await refusedEverywhere(h, refs, N1, 'on a revoked ref');
    },
  },
  {
    id: 'revoked-after-use-refused',
    rule: 'Revocation applies at every call: a ref revoked after a successful or a stale call is refused from then on by every operation, on the same link and on a new one, and nothing is recorded.',
    async run(h) {
      const refs = { pay: REF(1), unsub: REF(2), acc: REF(3) };
      const staleRef = REF(4);
      await h.seed.invoice(refs.pay, 'open'); await h.seed.contact(refs.unsub); await h.seed.document(refs.acc, 'rev-1');
      await h.seed.document(staleRef, 'rev-1'); await h.seed.document(staleRef, 'rev-2');
      assert.equal(await status(h.port.payStart(refs.pay, N1)), 'ok');
      assert.equal(await status(h.port.unsubscribe(refs.unsub, N1)), 'ok');
      assert.equal((await h.port.acceptDocument(refs.acc))?.version, 'rev-1');
      assert.equal(await status(h.port.accept(refs.acc, N1, ev('rev-1'))), 'ok');
      assert.equal(await status(h.port.accept(staleRef, N1, ev('rev-1'))), 'stale');
      for (const ref of [...Object.values(refs), staleRef]) await h.seed.revoke(ref);
      await refusedEverywhere(h, refs, N2, 'after revocation (new link)');
      assert.equal(await status(h.port.payStart(refs.pay, N1)), 'unknown', 'payStart after revocation (same link)');
      assert.equal(await status(h.port.unsubscribe(refs.unsub, N1)), 'unknown', 'unsubscribe after revocation (same link)');
      assert.equal(await status(h.port.accept(refs.acc, N1, ev('rev-1'))), 'unknown', 'accept after revocation (same link)');
      assert.equal(await status(h.port.accept(staleRef, N1, ev('rev-2'))), 'unknown', 'accept after a stale answer and revocation (same link)');
      assert.equal(await h.acceptance(staleRef, N1), null, 'nothing recorded after a stale answer and revocation');
    },
  },
  {
    id: 'unknown-and-wrong-kind-refs-refused',
    rule: 'A ref the port never had, or one of another kind (an invoice ref on an accept link, and so on), is refused by every operation, nothing is recorded and the real record of that ref is unchanged.',
    async run(h) {
      const [inv, con, doc, none] = [REF(1), REF(2), REF(3), REF(9)];
      await h.seed.invoice(inv, 'open'); await h.seed.contact(con); await h.seed.document(doc, 'rev-1');
      await refusedEverywhere(h, { pay: none, unsub: none, acc: none }, N1, 'on a ref the port never had');
      await refusedEverywhere(h, { pay: con, unsub: inv, acc: inv }, N1, 'on a ref of another kind');
      await refusedEverywhere(h, { pay: doc, unsub: doc, acc: con }, N2, 'on a ref of another kind');
      assert.equal(await h.subscribed(con), true, 'the contact is still subscribed after refused calls on its ref');
      assert.equal((await h.port.acceptDocument(doc))?.version, 'rev-1', 'the document still shows after refused calls on its ref');
      assert.equal(await status(h.port.payStart(inv, N1)), 'ok', 'the invoice can still be paid after refused calls on its ref');
    },
  },
  {
    id: 'single-use-under-concurrent-calls',
    rule: 'unsubscribe and accept: concurrent calls with the same (ref, nonce) give exactly one ok, the rest used, and one record.',
    async run({ port, seed, acceptance, subscribed }) {
      const [unsub, acc] = [REF(1), REF(2)];
      await seed.contact(unsub); await seed.document(acc, 'rev-1');
      const burst = (call) => Promise.all(Array.from({ length: 5 }, () => status(call())));
      const count = (list, s) => list.filter((x) => x === s).length;
      const u = await burst(() => port.unsubscribe(unsub, N1));
      assert.deepEqual([count(u, 'ok'), count(u, 'used')], [1, 4], `concurrent unsubscribe: ${u}`);
      assert.equal(await subscribed(unsub), false, 'the contact is unsubscribed');
      const a = await burst(() => port.accept(acc, N1, ev('rev-1')));
      assert.deepEqual([count(a, 'ok'), count(a, 'used')], [1, 4], `concurrent accept: ${a}`);
      assert.equal((await acceptance(acc, N1))?.docVersion, 'rev-1', 'one acceptance record');
    },
  },
  {
    id: 'single-use-repeat-is-used',
    rule: 'unsubscribe and accept: a second call with the same (ref, nonce) returns used.',
    async run({ port, seed }) {
      const [unsub, acc] = [REF(1), REF(2)];
      await seed.contact(unsub); await seed.document(acc, 'rev-1');
      assert.equal(await status(port.unsubscribe(unsub, N1)), 'ok');
      assert.equal(await status(port.unsubscribe(unsub, N1)), 'used', 'repeat unsubscribe');
      assert.equal(await status(port.accept(acc, N1, ev('rev-1'))), 'ok');
      assert.equal(await status(port.accept(acc, N1, ev('rev-1'))), 'used', 'repeat accept');
    },
  },
  {
    id: 'single-use-keyed-on-ref-and-nonce',
    rule: 'Single use is keyed on the pair (ref, nonce): the same nonce on another ref, or a new link (nonce) for the same accept ref, is not used, and it does not overwrite the earlier acceptance record.',
    async run({ port, seed, acceptance }) {
      const [u1, u2, a1, a2] = [REF(1), REF(2), REF(3), REF(4)];
      await seed.contact(u1); await seed.contact(u2); await seed.document(a1, 'rev-1'); await seed.document(a2, 'rev-1');
      assert.equal(await status(port.unsubscribe(u1, N1)), 'ok');
      assert.equal(await status(port.unsubscribe(u2, N1)), 'ok', 'same nonce, other ref (unsubscribe)');
      assert.equal(await status(port.accept(a1, N1, ev('rev-1'))), 'ok');
      assert.equal(await status(port.accept(a2, N1, ev('rev-1'))), 'ok', 'same nonce, other ref (accept)');
      assert.equal(await status(port.accept(a1, N2, ev('rev-1', 'en'))), 'ok', 'new nonce, same ref (accept)');
      assert.equal((await acceptance(a1, N1))?.locale, 'ar', 'the first acceptance record is unchanged');
      assert.equal((await acceptance(a1, N2))?.locale, 'en', 'the second acceptance has its own record');
    },
  },
  {
    id: 'pay-idempotent-until-paid',
    rule: 'payStart answers ok again for a repeat call (Back, double click) and for a started checkout, until the invoice is paid.',
    async run({ port, seed }) {
      const [open, started] = [REF(1), REF(2)];
      await seed.invoice(open, 'open'); await seed.invoice(started, 'checkout');
      for (const [ref, nonce, what] of [[open, N1, 'first call'], [open, N1, 'repeat call'], [open, N2, 'other link'], [started, N1, 'started checkout'], [started, N1, 'started checkout, repeat']]) {
        const r = await port.payStart(ref, nonce);
        assert.equal(r?.status, 'ok', what);
        assert.ok(typeof r.redirectUrl === 'string' && r.redirectUrl.startsWith('https://'), `${what}: https redirect`);
      }
    },
  },
  {
    id: 'pay-redirect-belongs-to-invoice',
    rule: "payStart sends each payer to their own invoice's checkout: two invoices paid through links with the same nonce get checkouts for their own ref.",
    async run({ port, seed, checkout }) {
      const [a, b] = [REF(1), REF(2)];
      await seed.invoice(a, 'open'); await seed.invoice(b, 'open');
      for (const ref of [a, b, a, b]) {
        const r = await port.payStart(ref, N1);
        assert.equal(r?.status, 'ok');
        assert.equal(await checkout(r.redirectUrl), ref, `the checkout is for ${ref}`);
      }
    },
  },
  {
    id: 'pay-used-only-when-paid',
    rule: 'payStart returns used only when the invoice is paid (and always once it is, even after a checkout was started); a payment still being confirmed returns pending, never used.',
    async run({ port, seed }) {
      const [pending, paid, later] = [REF(1), REF(2), REF(3)];
      await seed.invoice(pending, 'pending'); await seed.invoice(paid, 'paid'); await seed.invoice(later, 'open');
      assert.equal(await status(port.payStart(pending, N1)), 'pending', 'payment being confirmed');
      assert.equal(await status(port.payStart(pending, N1)), 'pending', 'payment being confirmed, repeat');
      assert.equal(await status(port.payStart(paid, N1)), 'used', 'paid invoice');
      assert.equal(await status(port.payStart(paid, N2)), 'used', 'paid invoice, other link');
      assert.equal(await status(port.payStart(later, N1)), 'ok', 'open invoice');
      await seed.invoice(later, 'paid'); // paid after a checkout was started: never hand out that checkout again
      assert.equal(await status(port.payStart(later, N1)), 'used', 'paid after checkout, same link');
      assert.equal(await status(port.payStart(later, N2)), 'used', 'paid after checkout, other link');
    },
  },
  {
    id: 'unsubscribe-takes-effect',
    rule: "unsubscribe 'ok' opts the contact out (and a repeat keeps it out); an 'unknown' answer changes nothing.",
    async run({ port, seed, subscribed }) {
      const [live, gone] = [REF(1), REF(2)];
      await seed.contact(live); await seed.contact(gone); await seed.revoke(gone);
      assert.equal(await subscribed(live), true, 'seeded as subscribed');
      assert.equal(await status(port.unsubscribe(live, N1)), 'ok');
      assert.equal(await subscribed(live), false, 'opted out after ok');
      assert.equal(await status(port.unsubscribe(live, N1)), 'used');
      assert.equal(await subscribed(live), false, 'still opted out after a repeat');
      assert.equal(await status(port.unsubscribe(gone, N1)), 'unknown');
      assert.equal(await subscribed(gone), true, 'unchanged after unknown');
    },
  },
  {
    id: 'unsubscribe-unknown-alerted',
    rule: "unsubscribe 'unknown' is logged or alerted by the port, for a ref it never had and for a revoked one (the page shows done, so silence would hide a routing bug).",
    async run({ port, seed, alerts }) {
      const [none, gone] = [REF(1), REF(2)];
      await seed.contact(gone); await seed.revoke(gone);
      for (const ref of [none, gone]) {
        assert.equal(await status(port.unsubscribe(ref, N1)), 'unknown');
        assert.ok((await alerts()).some((a) => a?.ref === ref), `an alert names the ${ref === none ? 'unknown' : 'revoked'} ref`);
      }
    },
  },
  {
    id: 'accept-refuses-stale-revision',
    rule: 'accept refuses (stale) a revision that is no longer current, records nothing, and leaves the link usable for the current revision.',
    async run({ port, seed, acceptance }) {
      const ref = REF(1);
      await seed.document(ref, 'rev-1');
      await seed.document(ref, 'rev-2'); // the text changed: a new immutable revision id
      assert.equal(await status(port.accept(ref, N1, ev('rev-1'))), 'stale');
      assert.equal(await acceptance(ref, N1), null, 'nothing recorded for a stale revision');
      assert.equal((await port.acceptDocument(ref))?.version, 'rev-2', 'acceptDocument shows the current revision');
      assert.equal(await status(port.accept(ref, N1, ev('rev-2'))), 'ok', 'same link, current revision, after a stale refusal');
    },
  },
  {
    id: 'accept-records-proven-revision',
    rule: 'accept records the revision id the confirmation proved, with the time and locale it was given.',
    async run({ port, seed, acceptance }) {
      const ref = REF(1);
      await seed.document(ref, 'rev-7', 'Synthetic terms');
      assert.deepEqual(await port.acceptDocument(ref), { title: 'Synthetic terms', version: 'rev-7' });
      assert.equal(await status(port.accept(ref, N1, ev('rev-7', 'en'))), 'ok');
      const rec = await acceptance(ref, N1);
      assert.equal(rec?.docVersion, 'rev-7', 'revision recorded');
      assert.equal(rec?.at, AT, 'time recorded');
      assert.equal(rec?.locale, 'en', 'locale recorded');
    },
  },
  {
    id: 'storefront-lookup',
    rule: 'storefront answers a known slug with an object and an unknown slug with null.',
    async run({ port, seed }) {
      await seed.storefront('synthetic-shop');
      assert.ok(await port.storefront('synthetic-shop'), 'a known slug');
      assert.equal(await port.storefront('never-seeded-shop'), null, 'an unknown slug');
    },
  },
];

// Frozen to the leaves, so a caller cannot swap a check out of the suite it claims to pass.
export const CHECKS = Object.freeze(CHECK_LIST.map((c) => Object.freeze({ ...c })));

/** Runs every check on a fresh harness from `createHarness` (may be async). Never throws; returns [{ id, rule, ok, message? }]. */
export async function runConformance(createHarness) {
  const results = [];
  for (const c of CHECKS) {
    try {
      await c.run(await createHarness());
      results.push({ id: c.id, rule: c.rule, ok: true });
    } catch (e) {
      results.push({ id: c.id, rule: c.rule, ok: false, message: String(e?.message ?? e) });
    }
  }
  return results;
}

/** Runs the suite and throws one error naming every failed check; returns the results when all pass. Use this in a test. */
export async function assertConformance(createHarness) {
  const results = await runConformance(createHarness);
  const failed = results.filter((r) => !r.ok);
  if (failed.length) throw new assert.AssertionError({ message: `port conformance failed: ${failed.map((r) => `${r.id} (${r.message})`).join('; ')}` });
  return results;
}
