import assert from 'node:assert/strict';
import test from 'node:test';
import { createHmac } from 'node:crypto';
import { PURPOSES, signConfirmation, signToken, verifyConfirmation, verifyToken } from './tokens.mjs';

const K1 = 'a'.repeat(40);
const K2 = 'b'.repeat(40);
const keys = { active: 'k1', secrets: { k1: K1 } };
const T0 = Date.UTC(2030, 0, 1);
const clock = (ms) => () => ms;
const mk = (o = {}) => signToken(keys, { purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 3600, now: clock(T0), ...o });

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
  const rotated = { active: 'k2', secrets: { k1: K1, k2: K2 } };
  assert.equal(verifyToken(rotated, old, 'pay', clock(T0)).ok, true);
  assert.equal(verifyToken({ active: 'k2', secrets: { k2: K2 } }, old, 'pay', clock(T0)).ok, false);
  const fresh = signToken(rotated, { purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 60, now: clock(T0) });
  assert.match(fresh, /^v1\.k2\.pay\./);
});

test('missing or short keys throw (deployment error, not "invalid link")', () => {
  assert.throws(() => verifyToken(null, 'x', 'pay'));
  assert.throws(() => verifyToken({ active: 'k1', secrets: { k1: 'short' } }, 'x', 'pay'));
  assert.throws(() => signToken({ active: 'k1', secrets: {} }, { purpose: 'pay', ref: 'inv_synth_0001', ttlSeconds: 60 }));
});

test('each token is unique (nonce) so the backend can enforce single use', () => {
  assert.notEqual(mk(), mk());
});

test('unsubscribe links outlive 90 days (a year-old opt-out link still verifies); pay and accept stay at 14 days', () => {
  const u = signToken(keys, { purpose: 'unsubscribe', ref: 'inv_synth_0001', ttlSeconds: 3 * 365 * 24 * 3600, now: clock(T0) });
  assert.equal(verifyToken(keys, u, 'unsubscribe', clock(T0 + 400 * 24 * 3600 * 1000)).ok, true);
  assert.equal(PURPOSES.pay.maxTtlSeconds, 14 * 24 * 3600);
  assert.equal(PURPOSES.accept.maxTtlSeconds, 14 * 24 * 3600);
});

test('purposes must be registered: prototype names are refused when signing and verifying', () => {
  for (const purpose of ['constructor', '__proto__', 'toString', 'hasOwnProperty']) {
    assert.throws(() => signToken(keys, { purpose, ref: 'inv_synth_0001', ttlSeconds: 60 }), /unknown purpose/);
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
  const rotated = { active: 'k2', secrets: { k1: K1, k2: K2 } };
  assert.equal(verifyConfirmation(rotated, c, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' }), true);
  for (const junk of [undefined, '', 'k1', 'k1.', '__proto__.x', 'k9.abc', 42]) assert.equal(verifyConfirmation(keys, junk, { ref: 'inv_synth_0001', nonce: 'AAAAAAAAAAAA', rev: 'v7' }), false);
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
