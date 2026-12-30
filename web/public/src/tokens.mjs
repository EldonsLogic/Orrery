// Signed, expiring, purpose-bound link tokens (pay, unsubscribe, accept).
// Format: v1.<kid>.<purpose>.<payload b64url>.<hmac b64url>. The payload holds only an opaque ref and times.
// The token proves "we issued this link"; it carries no tenant data and grants nothing by itself.
// Single use and the tenant lookup belong to the backend port (see handler.mjs); this module fails closed.
// Keys are per purpose (WEB-056); rotation and leak steps are in docs/runbooks/public-link-keys.md.
import { Buffer } from 'node:buffer';
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

export const PURPOSES = Object.freeze({
  pay: { maxTtlSeconds: 14 * 24 * 3600 },
  // An opt-out link in an old email must keep working (one-click unsubscribe rules, PDPL objection right): ten years.
  // Revocation is the port's job (it can refuse a ref), not expiry.
  unsubscribe: { maxTtlSeconds: 3650 * 24 * 3600 },
  accept: { maxTtlSeconds: 14 * 24 * 3600 },
});
const CLOCK_SKEW = 60;
export const REF = /^[A-Za-z0-9_-]{8,64}$/;
export const KID = /^[A-Za-z0-9_-]{1,16}$/;
export const MIN_SECRET = 43; // 32 random bytes as base64url, the value the key runbook generates
export const SECRET = /^[A-Za-z0-9_-]+$/;
const b64 = (buf) => Buffer.from(buf).toString('base64url');

/**
 * keys (WEB-056): one key set per purpose, { pay: set, accept: set, unsubscribe: set }, each set { active: kid, secrets: { kid: secretString } }.
 * Old kids stay verifiable during rotation. Pay and accept rotate with a 14-day overlap (their longest link life); the
 * unsubscribe set keeps every key that signed a live link (ten years). A key verifies only its own purpose, so a leaked pay key
 * cannot sign an unsubscribe or accept link. The accept set also makes the accept confirmation proofs.
 * A missing set, an array where an object belongs, a bad kid, a secret under MIN_SECRET characters or not base64url, or one secret
 * under two kids (same purpose or not) is a deployment
 * error (throws; the handler answers 503). Error texts name the purpose only, never a secret.
 */
const isMap = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
function assertKeys(keys) {
  if (!isMap(keys)) throw new Error('token keys not configured');
  const owner = new Map();
  for (const purpose of Object.keys(PURPOSES)) {
    const set = Object.hasOwn(keys, purpose) ? keys[purpose] : undefined;
    if (!isMap(set) || !isMap(set.secrets) || typeof set.active !== 'string' || !KID.test(set.active)) throw new Error(`token keys not configured for ${purpose}`);
    if (!Object.hasOwn(set.secrets, set.active)) throw new Error(`active key missing for ${purpose}`);
    for (const kid of Object.keys(set.secrets)) {
      const s = set.secrets[kid];
      if (!KID.test(kid)) throw new Error(`bad key id in ${purpose} (1 to 16 characters A-Z a-z 0-9 _ -)`);
      if (typeof s !== 'string' || s.length < MIN_SECRET) throw new Error(`token secret too short in ${purpose} (min ${MIN_SECRET} chars)`);
      // base64url only (the runbook's output): HMAC pads a short key with zero bytes, so a secret plus a trailing NUL would be
      // the same key under a different string and slip past the duplicate check below.
      if (!SECRET.test(s)) throw new Error(`token secret not base64url in ${purpose} (A-Z a-z 0-9 _ -)`);
      if (owner.has(s)) throw new Error(owner.get(s) === purpose ? `the same token secret under two key ids in ${purpose}` : 'a token secret is used for more than one purpose');
      owner.set(s, purpose);
    }
  }
}
const setFor = (keys, purpose) => keys[purpose];

const mac = (secret, signed) => createHmac('sha256', secret).update(signed).digest();

/** `ref` and `nonce` of a real link are the two that the gateway's `issue_link` gave: the gateway refuses a number it never issued (ADR-0189).
 * Without a nonce it makes one, which only the synthetic preview adapter and tests take. */
export function signToken(keys, { purpose, ref, ttlSeconds, nonce = b64(randomBytes(9)), now = () => Date.now() }) {
  assertKeys(keys);
  if (typeof purpose !== 'string' || !Object.hasOwn(PURPOSES, purpose)) throw new Error('unknown purpose'); // not constructor, __proto__, toString
  const rule = PURPOSES[purpose];
  if (!REF.test(ref)) throw new Error('bad ref');
  if (typeof nonce !== 'string' || !NONCE.test(nonce)) throw new Error('bad nonce');
  if (!Number.isInteger(ttlSeconds) || ttlSeconds <= 0 || ttlSeconds > rule.maxTtlSeconds) throw new Error('bad ttl');
  const iat = Math.floor(now() / 1000);
  const payload = b64(JSON.stringify({ r: ref, i: iat, e: iat + ttlSeconds, n: nonce }));
  const set = setFor(keys, purpose);
  const signed = `v1.${set.active}.${purpose}.${payload}`;
  return `${signed}.${b64(mac(set.secrets[set.active], signed))}`;
}

/** Returns { ok: true, ref, nonce, expiresAt, kid } (kid: the key that signed this link) or { ok: false, reason: 'invalid' | 'expired' }. Never throws on bad input. */
export function verifyToken(keys, token, expectedPurpose, now = () => Date.now()) {
  const bad = { ok: false, reason: 'invalid' };
  assertKeys(keys); // a misconfigured deployment throws (the handler answers 503); it is not "invalid link"
  try {
    if (typeof token !== 'string' || token.length > 512 || !Object.hasOwn(PURPOSES, expectedPurpose)) return bad;
    const parts = token.split('.');
    if (parts.length !== 5 || parts[0] !== 'v1') return bad;
    const [, kid, purpose, payload, sig] = parts;
    const set = setFor(keys, expectedPurpose); // only the expected purpose's keys are tried: a pay key never verifies an unsubscribe link
    const secret = Object.hasOwn(set.secrets, kid) ? set.secrets[kid] : undefined;
    if (typeof secret !== 'string' || secret.length < MIN_SECRET) return bad;
    const want = mac(secret, `v1.${kid}.${purpose}.${payload}`);
    // Compare the text form: base64url decoding is lenient (spare final bits), so comparing decoded bytes would let
    // several different strings verify for one token. One token, one string (never key anything on it anyway, see README).
    const got = Buffer.from(sig, 'utf8');
    const wantText = Buffer.from(b64(want), 'utf8');
    if (got.length !== wantText.length || !timingSafeEqual(got, wantText)) return bad;
    if (purpose !== expectedPurpose) return bad; // a pay link never works as an unsubscribe link
    const p = JSON.parse(Buffer.from(payload, 'base64url').toString('utf8'));
    if (typeof p.n !== 'string' || !/^[A-Za-z0-9_-]{12}$/.test(p.n) || typeof p.r !== 'string' || !REF.test(p.r) || !Number.isInteger(p.i) || !Number.isInteger(p.e)) return bad;
    if (p.e - p.i > PURPOSES[purpose].maxTtlSeconds || p.e <= p.i) return bad;
    const t = Math.floor(now() / 1000);
    if (p.i > t + CLOCK_SKEW) return bad;
    if (t >= p.e) return { ok: false, reason: 'expired' };
    return { ok: true, ref: p.r, nonce: p.n, expiresAt: p.e, kid };
  } catch {
    return bad;
  }
}

// Accept confirmation: an integrity-protected proof that OUR confirm page issued this revision for this link. The page puts it in
// a hidden field next to the revision; POST refuses any revision whose proof does not verify, so an edited or replayed form cannot
// record acceptance of a version nobody was shown. It is MAC-bound to (ref, nonce, revision) under a domain tag, so it is never
// valid as a link token. Format: <kid>.<mac b64url>. `rev` is the port's immutable revision id (a new text is a new id, never an edit).
// A string of 1 to 128 UTF-16 units with no C0 control character or DEL and no unpaired surrogate (one would not survive the
// UTF-8 round trip of the form POST, so the page would render but its POST would fail). Checked by code unit, not by a regex.
// Exported so the handler checks a revision from the port at the same boundary before signing (a bad one is a port fault, not a crash).
export const isRevision = (s) => typeof s === 'string' && revOk(s);
const revOk = (s) => {
  if (s.length < 1 || s.length > 128) return false;
  for (let k = 0; k < s.length; k++) {
    const c = s.charCodeAt(k);
    if (c <= 0x1f || c === 0x7f) return false;
    if (c >= 0xdc00 && c <= 0xdfff) return false; // low surrogate with no high one before it
    if (c >= 0xd800 && c <= 0xdbff) {
      const n = s.charCodeAt(k + 1); // NaN past the end
      if (!(n >= 0xdc00 && n <= 0xdfff)) return false;
      k++; // skip the paired low surrogate
    }
  }
  return true;
};
export const NONCE = /^[A-Za-z0-9_-]{12}$/;
const confirmationInput = ({ ref, nonce, rev }) => {
  if (typeof ref !== 'string' || !REF.test(ref) || typeof nonce !== 'string' || !NONCE.test(nonce) || !isRevision(rev)) return null;
  return JSON.stringify(['seshna-accept-confirmation-v1', ref, nonce, rev]); // JSON array: no field can run into the next
};

export function signConfirmation(keys, fields) {
  assertKeys(keys);
  const input = confirmationInput(fields);
  if (input === null) throw new Error('bad confirmation fields');
  const set = setFor(keys, 'accept');
  return `${set.active}.${b64(mac(set.secrets[set.active], input))}`;
}

/** true only for a proof made by a loaded key for exactly these fields. Never throws on bad input (a misconfigured key set throws, as verifyToken does). */
export function verifyConfirmation(keys, proof, fields) {
  assertKeys(keys);
  try {
    const input = confirmationInput(fields);
    if (input === null || typeof proof !== 'string' || proof.length > 80) return false;
    const dot = proof.indexOf('.');
    const kid = proof.slice(0, dot);
    const sig = proof.slice(dot + 1);
    const set = setFor(keys, 'accept');
    const secret = dot > 0 && KID.test(kid) && Object.hasOwn(set.secrets, kid) ? set.secrets[kid] : undefined;
    if (typeof secret !== 'string' || secret.length < MIN_SECRET) return false;
    const got = Buffer.from(sig, 'utf8');
    const want = Buffer.from(b64(mac(secret, input)), 'utf8');
    return got.length === want.length && timingSafeEqual(got, want);
  } catch {
    return false;
  }
}
