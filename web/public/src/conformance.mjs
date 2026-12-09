// Port conformance suite for the public pages (WEB-057). Exported so any port adapter can run it unchanged:
// the fixture port here (conformance.test.mjs) and the gateway adapter (WEB-061).
// A harness is { port, seed, alerts, acceptance } as described in fixture-port.mjs; each check gets a fresh one.
// Every seed call is awaited, so a harness backed by a real store may seed asynchronously.
// Refs and nonces are synthetic and follow the token formats (ref 8-64 chars, nonce 12 chars).
import assert from 'node:assert/strict';

const REF = (n) => `ref_conformance_${String(n).padStart(4, '0')}`;
const N1 = 'nonceAAAAAA1';
const N2 = 'nonceBBBBBB2';
const AT = '2030-01-01T00:00:00.000Z';
const ev = (docVersion, locale = 'ar') => ({ at: AT, docVersion, locale });
const status = async (p) => (await p)?.status;

export const CHECKS = Object.freeze([
  {
    id: 'revoked-refs-refused',
    rule: 'A revoked ref is refused by every operation, even with a valid token.',
    async run({ port, seed }) {
      const [pay, unsub, acc] = [REF(1), REF(2), REF(3)];
      await seed.invoice(pay, 'open'); await seed.contact(unsub); await seed.document(acc, 'rev-1');
      await seed.revoke(pay); await seed.revoke(unsub); await seed.revoke(acc);
      assert.equal(await status(port.payStart(pay, N1)), 'unknown', 'payStart on a revoked ref');
      assert.equal(await status(port.unsubscribe(unsub, N1)), 'unknown', 'unsubscribe on a revoked ref');
      assert.equal(await port.acceptDocument(acc), null, 'acceptDocument on a revoked ref');
      assert.equal(await status(port.accept(acc, N1, ev('rev-1'))), 'unknown', 'accept on a revoked ref');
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
    id: 'unsubscribe-unknown-alerted',
    rule: "unsubscribe 'unknown' is logged or alerted by the port (the page shows done, so silence would hide a routing bug).",
    async run({ port, alerts }) {
      const ref = REF(1);
      assert.equal(await status(port.unsubscribe(ref, N1)), 'unknown');
      assert.ok((await alerts()).some((a) => a?.ref === ref), 'an alert names the unknown ref');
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
]);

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
