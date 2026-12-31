import assert from 'node:assert/strict';
import test from 'node:test';
import { createHmac, randomBytes } from 'node:crypto';
import { PURPOSES, signConfirmation, signToken, verifyConfirmation, verifyToken } from './tokens.mjs';

const K1 = 'a'.repeat(43);
const K2 = 'b'.repeat(43);
const U1 = 'u'.repeat(43);
const A1 = 'c'.repeat(43);
// Per-purpose key sets (WEB-056): pay uses K1 here, so the older single-set tests below read as the pay set.
const ring = (pay) => ({ pay, accept: { active: 'a1', secrets: { a1: A1 } }, unsubscribe: { active: 'u1', secrets: { u1: U1 } } });
const keys = ring({ active: 'k1', secrets: { k1: K1 } });
const T0 = Date.UTC(2030, 0, 1);
const clock = (ms) => () => ms;
const num = () => randomBytes(9).toString('base64url'); // stands for the number that issue_link gives
const mk = (o = {}) => signToken(keys, { nonce: num(), purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 3600, now: clock(T0), ...o });

test('valid token round trips and is purpose bound', () => {
  const tok = mk();
  const v = verifyToken(keys, tok, 'pay', clock(T0 + 1000));
  assert.equal(v.ok, true);
  assert.equal(v.ref, 'inv_synth_0001');
  assert.equal(verifyToken(keys, tok, 'unsubscribe', clock(T0)).ok, false);
  assert.equal(verifyToken(keys, tok, 'accept', clock(T0)).ok, false);
});

test('expired at the boundary', () => {
  const tok = mk();
  assert.equal(verifyToken(keys, tok, 'pay', clock(T0 + 3599_000)).ok, true);
  assert.deepEqual(verifyToken(keys, tok, 'pay', clock(T0 + 3600_000)), { ok: false, reason: 'expired' });
});

test('tampered payload, signature, purpose and kid are all invalid', () => {
  const [v, kid, purpose, payload, sig] = mk().split('.');
  const flip = (s) => (s[0] === 'A' ? 'B' : 'A') + s.slice(1);
  for (const t of [`${v}.${kid}.${purpose}.${flip(payload)}.${sig}`, `${v}.${kid}.${purpose}.${payload}.${flip(sig)}`, `${v}.${kid}.unsubscribe.${payload}.${sig}`, `${v}.zz.${purpose}.${payload}.${sig}`]) {
    assert.deepEqual(verifyToken(keys, t, 'pay', clock(T0)), { ok: false, reason: 'invalid' });
  }
});

test('malformed input never throws', () => {
  for (const t of ['', 'x', 'v1....', 'v1.k1.pay.@@.@@', null, undefined, 42, 'v1.__proto__.pay.a.b', 'a'.repeat(600)]) {
    assert.equal(verifyToken(keys, t, 'pay', clock(T0)).ok, false);
  }
});

test('token from the future beyond skew is rejected', () => {
  const tok = mk({ now: clock(T0 + 3600_000) });
  assert.equal(verifyToken(keys, tok, 'pay', clock(T0)).ok, false);
});

test('ttl above the purpose maximum cannot be signed, and a forged long ttl fails', () => {
  assert.throws(() => mk({ ttlSeconds: PURPOSES.pay.maxTtlSeconds + 1 }));
  assert.throws(() => mk({ ttlSeconds: 0 }));
  assert.throws(() => mk({ purpose: 'nope' }));
  assert.throws(() => mk({ ref: 'short' }));
});

test('key rotation: old kid still verifies, unknown kid does not', () => {
  const old = mk();
  const rotated = ring({ active: 'k2', secrets: { k1: K1, k2: K2 } });
  assert.equal(verifyToken(rotated, old, 'pay', clock(T0)).ok, true);
  assert.equal(verifyToken(ring({ active: 'k2', secrets: { k2: K2 } }), old, 'pay', clock(T0)).ok, false);
  const fresh = signToken(rotated, { nonce: num(), purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 60, now: clock(T0) });
  assert.match(fresh, /^v1\.k2\.pay\./);
});

test('missing or short keys throw (deployment error, not "invalid link")', () => {
  assert.throws(() => verifyToken(null, 'x', 'pay'));
  assert.throws(() => verifyToken(ring({ active: 'k1', secrets: { k1: 'short' } }), 'x', 'pay'));
  assert.throws(() => signToken(ring({ active: 'k1', secrets: {} }), { nonce: num(), purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 60 }));
});

test('unsubscribe links outlive 90 days (a year-old opt-out link still verifies); pay and accept stay at 14 days', () => {
  const u = signToken(keys, { nonce: num(), purpose: 'unsubscribe', ref: 'inv_synth_0001', ttlSeconds: 3 * 365 * 24 * 3600, now: clock(T0) });
  assert.equal(verifyToken(keys, u, 'unsubscribe', clock(T0 + 400 * 24 * 3600 * 1000)).ok, true);
  assert.equal(PURPOSES.pay.maxTtlSeconds, 14 * 24 * 3600);
  assert.equal(PURPOSES.accept.maxTtlSeconds, 14 * 24 * 3600);
});

test('purposes must be registered: prototype names are refused when signing and verifying', () => {
  for (const purpose of ['constructor', '__proto__', 'toString', 'hasOwnProperty']) {
    assert.throws(() => signToken(keys, { nonce: num(), purpose, ref: 'inv_synth_0001', ttlSeconds: 60 }), /unknown purpose/);
    assert.equal(verifyToken(keys, mk(), purpose).ok, false);
  }
});

test('a token string is canonical: altering the last signature character never verifies', () => {
  const tk = mk();
  assert.equal(verifyToken(keys, tk, 'pay', clock(T0)).ok, true);
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
  for (const c of alphabet) {
    const variant = tk.slice(0, -1) + c;
    assert.equal(verifyToken(keys, variant, 'pay', clock(T0)).ok, variant === tk, variant);
  }
});

test('a payload whose ref is not a string is refused even if correctly signed (no coercion)', () => {
  const payload = Buffer.from(JSON.stringify({ r: 12345678, i: T0 / 1000, e: T0 / 1000 + 60, n: 'AAAAAAAAAAAA' })).toString('base64url');
  const signed = `v1.k1.pay.${payload}`;
  const tk = `${signed}.${createHmac('sha256', K1).update(signed).digest('base64url')}`;
  assert.deepEqual(verifyToken(keys, tk, 'pay', clock(T0)), { ok: false, reason: 'invalid' });
});

test('confirmation proof: bound to ref, nonce and revision, key rotation works, junk is refused', () => {
  const c = signConfirmation(keys, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' });
  assert.equal(verifyConfirmation(keys, c, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' }), true);
  for (const bad of [{ ref: 'inv_synth_0002' }, { nonce: 'BBBBBBBBBBBB' }, { rev: 'v8' }]) {
    assert.equal(verifyConfirmation(keys, c, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7', ...bad }), false);
  }
  const rotated = { ...keys, accept: { active: 'a2', secrets: { a1: A1, a2: K2 } } };
  assert.equal(verifyConfirmation(rotated, c, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' }), true);
  for (const junk of [undefined, '', 'a1', 'a1.', '__proto__.x', 'k9.abc', 42]) assert.equal(verifyConfirmation(keys, junk, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' }), false);
  // not a token: a confirmation never verifies as a link token and the reverse
  assert.equal(verifyToken(keys, c, 'accept', clock(T0)).ok, false);
  assert.throws(() => signConfirmation(keys, { ref: 'x', nonce: 'AAAAAAAAAAAA', rev: 'v7' }));
  assert.throws(() => signConfirmation(keys, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: '' }));
});

test('confirmation revision: control characters and over-long ids are refused, other text is kept', () => {
  const f = (rev) => ({ ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev });
  for (const bad of ['a\u0000b', 'a\nb', 'a\tb', 'a\u001fb', 'a\u007fb', 'x'.repeat(129), '\ud800', 'a\udc00', '\ud800x', '\udc00\ud800', 'v1\udc00']) assert.throws(() => signConfirmation(keys, f(bad)), undefined, JSON.stringify(bad));
  for (const ok of ['v7', 'x'.repeat(128), 'rev \u0080 ال', 'a b', 'v\ud83d\ude00', '\ud83d\ude00']) assert.doesNotThrow(() => signConfirmation(keys, f(ok)), JSON.stringify(ok));
  assert.equal(verifyConfirmation(keys, signConfirmation(keys, f('v7')), f('v7\n')), false);
});

// WEB-056 acceptance: per-purpose key sets.
const mkU = (k = keys, o = {}) => signToken(k, { nonce: num(), purpose: 'unsubscribe', ref: 'sub_synth_0001', ttlSeconds: 5 * 365 * 24 * 3600, now: clock(T0), ...o });
const forge = (secret, kid, purpose) => {
  const payload = Buffer.from(JSON.stringify({ r: 'sub_synth_0001', i: T0 / 1000, e: T0 / 1000 + 3600, n: 'AAAAAAAAAAAA' })).toString('base64url');
  const signed = `v1.${kid}.${purpose}.${payload}`;
  return `${signed}.${createHmac('sha256', secret).update(signed).digest('base64url')}`;
};

test('WEB-056: each purpose signs with its own key set', () => {
  assert.match(mk(), /^v1\.k1\.pay\./);
  assert.match(mkU(), /^v1\.u1\.unsubscribe\./);
  assert.match(signToken(keys, { nonce: num(), purpose: 'accept', ref: 'inv_synth_0001', ttlSeconds: 60, now: clock(T0) }), /^v1\.a1\.accept\./);
});

test('WEB-056: a pay key rotation (old pay key removed) leaves old unsubscribe links valid', () => {
  const u = mkU();
  const p = mk();
  const overlap = ring({ active: 'k2', secrets: { k1: K1, k2: K2 } });
  const after = ring({ active: 'k2', secrets: { k2: K2 } });
  assert.equal(verifyToken(overlap, p, 'pay', clock(T0)).ok, true); // during the 14-day overlap old pay links still work
  assert.equal(verifyToken(after, p, 'pay', clock(T0)).ok, false); // after it the old pay key is gone
  for (const k of [overlap, after]) assert.equal(verifyToken(k, u, 'unsubscribe', clock(T0 + 4 * 365 * 24 * 3600 * 1000)).ok, true);
});

test('WEB-056: a leaked pay key cannot sign an unsubscribe (or accept) link, whatever kid it claims', () => {
  for (const kid of ['k1', 'u1', 'a1']) {
    assert.equal(verifyToken(keys, forge(K1, kid, 'unsubscribe'), 'unsubscribe', clock(T0)).ok, false, kid);
    assert.equal(verifyToken(keys, forge(K1, kid, 'accept'), 'accept', clock(T0)).ok, false, kid);
  }
  assert.equal(verifyToken(keys, forge(U1, 'u1', 'unsubscribe'), 'unsubscribe', clock(T0)).ok, true); // control: the right key works
  // and a pay key cannot make an accept confirmation proof
  const f = { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' };
  const payOnly = { pay: keys.pay, accept: { active: 'k1', secrets: { k1: K1 } }, unsubscribe: keys.unsubscribe };
  assert.throws(() => signConfirmation(payOnly, f)); // a pay secret loaded as an accept key is refused (shared secret)
  const proofWith = (secret, kid) => `${kid}.${createHmac('sha256', secret).update(JSON.stringify(['seshna-accept-confirmation-v1', f.ref, f.nonce, f.rev])).digest('base64url')}`;
  for (const kid of ['a1', 'k1', 'u1']) {
    assert.equal(verifyConfirmation(keys, proofWith(K1, kid), f), false, `pay secret under ${kid}`);
    assert.equal(verifyConfirmation(keys, proofWith(U1, kid), f), false, `unsubscribe secret under ${kid}`);
  }
});

test('WEB-056: accept proofs are made and checked with the accept set, and no other', () => {
  const f = { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' };
  const want = `a1.${createHmac('sha256', A1).update(JSON.stringify(['seshna-accept-confirmation-v1', f.ref, f.nonce, f.rev])).digest('base64url')}`;
  assert.equal(signConfirmation(keys, f), want); // the accept set's active kid and secret
  assert.equal(verifyConfirmation(keys, want, f), true);
});

test('WEB-056: a missing purpose set or a secret shared between purposes fails closed', () => {
  assert.throws(() => verifyToken({ pay: keys.pay, accept: keys.accept }, mk(), 'pay'), /unsubscribe/);
  assert.throws(() => verifyToken({ active: 'k1', secrets: { k1: K1 } }, mk(), 'pay')); // the old single-set format is refused
  assert.throws(() => verifyToken({ ...keys, unsubscribe: { active: 'u1', secrets: { u1: U1, old: K1 } } }, mk(), 'pay'), /more than one purpose/);
  assert.throws(() => signToken({ ...keys, accept: { active: 'a1', secrets: { a1: A1, x: 'short' } } }, { nonce: num(), purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 60 }));
});

test('WEB-056: the active kid must be a string naming a key of its own set', () => {
  for (const active of ['k9', 'toString']) assert.throws(() => verifyToken(ring({ active, secrets: { k1: K1 } }), 'x', 'pay'), /active key missing for pay/, active);
  assert.throws(() => verifyToken(ring({ active: 1, secrets: { 1: K1 } }), 'x', 'pay'), /not configured for pay/); // no numeric coercion
});

test('WEB-056: one secret under two kids is refused, also inside one purpose', () => {
  assert.throws(() => verifyToken(ring({ active: 'k2', secrets: { k1: K1, k2: K1 } }), 'x', 'pay'), /same token secret under two key ids in pay/);
});

test('WEB-056: a secret must be at least 43 characters (32 random bytes, base64url); a bad kid has its own error', () => {
  assert.throws(() => verifyToken(ring({ active: 'k1', secrets: { k1: 'a'.repeat(42) } }), 'x', 'pay'), /secret too short in pay \(min 43 chars\)/);
  assert.throws(() => verifyToken(ring({ active: 'k1', secrets: { k1: K1, old: 'b'.repeat(42) } }), 'x', 'pay'), /secret too short/); // not only the active one
  assert.doesNotThrow(() => verifyToken(ring({ active: 'k1', secrets: { k1: K1 } }), 'x', 'pay'));
  assert.throws(() => verifyToken(ring({ active: 'k1', secrets: { k1: K1, 'bad.kid': K2 } }), 'x', 'pay'), /bad key id in pay/);
});

test('WEB-056: a secret is base64url only, so a near-copy of another secret cannot load as a second key', () => {
  for (const tail of ['\u0000', ' ', '\n', '=', '+', '/']) {
    assert.throws(() => verifyToken(ring({ active: 'k1', secrets: { k1: K1 + tail } }), 'x', 'pay'), /token secret not base64url in pay/, JSON.stringify(tail));
    assert.throws(() => verifyToken({ ...keys, unsubscribe: { active: 'u1', secrets: { u1: K1 + tail } } }, 'x', 'pay'), /not base64url in unsubscribe/, JSON.stringify(tail));
  }
  assert.doesNotThrow(() => verifyToken(ring({ active: 'k1', secrets: { k1: 'Az09_-'.repeat(8) } }), 'x', 'pay'));
});

test('WEB-056: arrays are refused for the key ring, a set and its secrets', () => {
  assert.throws(() => verifyToken([keys.pay, keys.accept, keys.unsubscribe], 'x', 'pay'), /token keys not configured/);
  assert.throws(() => verifyToken(Object.assign([], keys), 'x', 'pay'), /token keys not configured/);
  assert.throws(() => verifyToken(ring(Object.assign(['k1'], { active: 'k1', secrets: { k1: K1 } })), 'x', 'pay'), /not configured for pay/);
  assert.throws(() => verifyToken(ring({ active: '0', secrets: [K1] }), 'x', 'pay'), /not configured for pay/);
});

test('signToken takes the link number the gateway made, and refuses one of another shape', () => {
  const nonce = 'nonceAAAAAA1';
  for (const purpose of Object.keys(PURPOSES)) {
    const t = mk({ purpose, nonce });
    assert.equal(verifyToken(keys, t, purpose, clock(T0)).nonce, nonce);
  }
  assert.throws(() => signToken(keys, { purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 3600 }), /bad nonce/); // a signer that forgets it fails at once
  for (const bad of [undefined, null, '', 'short', `${nonce}x`, `${nonce}\n`, 'nonce AAAAA1', 5, [nonce]]) assert.throws(() => mk({ nonce: bad }), /bad nonce/);
});
