// Shared rate-limit store (WEB-055) over a Redis-compatible REST pipeline endpoint, with fetch only (no dependency).
// Wire format: POST <url>/pipeline, `Authorization: Bearer <token>`, body a JSON array of commands, reply one {result} or {error}
// per command (https://upstash.com/docs/redis/features/restapi, accessed 2026-12-09). UNVERIFIED against a live store until a
// preview run (ADR-0018); the provider and its region are a founder decision. Every fault throws, so the handler's failure
// modes apply (pay, accept and storefront 503; unsubscribe fails open); it never falls back to per-instance memory.
import { createHmac } from 'node:crypto';

const MIN_SECRET = 43; // 32 random bytes as base64url, as for the link keys (WEB-056)

function int(v) {
  const n = typeof v === 'number' ? v : NaN;
  if (!Number.isSafeInteger(n) || n < 0) throw new Error('rate-limit store: bad reply');
  return n;
}

/** { url (https, no credentials), token, keySecret (43+ chars, not the token), fetch?, timeoutMs? } -> { hit, get } */
export function restStore({ url, token, keySecret, fetch: send = globalThis.fetch, timeoutMs = 250 }) {
  let base;
  try { base = new URL(url); } catch { throw new Error('rate-limit store: bad url'); }
  if (base.protocol !== 'https:' || base.username || base.password) throw new Error('rate-limit store: url must be https without credentials');
  if (typeof token !== 'string' || !token) throw new Error('rate-limit store: token missing');
  if (typeof keySecret !== 'string' || keySecret.length < MIN_SECRET) throw new Error('rate-limit store: key secret too short');
  if (keySecret === token) throw new Error('rate-limit store: key secret must differ from the token');
  const endpoint = `${base.origin}${base.pathname.replace(/\/+$/, '')}/pipeline`;
  // Keys hold client addresses and refs: only a keyed hash leaves the process (an unkeyed hash of an IPv4 address is reversible).
  const storeKey = (key, windowId) => `rl:${createHmac('sha256', keySecret).update(`${key}|${windowId}`).digest('base64url')}`;

  async function pipeline(cmds) {
    const res = await send(endpoint, {
      method: 'POST',
      headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify(cmds),
      redirect: 'error',
      signal: globalThis.AbortSignal.timeout(timeoutMs),
    });
    if (!res.ok) throw new Error('rate-limit store: http error');
    const out = await res.json();
    if (!Array.isArray(out) || out.length !== cmds.length || out.some((r) => !r || typeof r !== 'object' || 'error' in r)) throw new Error('rate-limit store: bad reply');
    return out.map((r) => r.result);
  }

  return {
    // SET NX EX starts the counter with an expiry (twice the window, so it outlives its window); INCR keeps that expiry.
    async hit(key, windowId, windowSeconds) {
      if (!Number.isSafeInteger(windowSeconds) || windowSeconds < 1) throw new Error('rate-limit store: window length missing');
      const k = storeKey(key, windowId);
      const [, n] = await pipeline([['SET', k, '0', 'EX', String(2 * windowSeconds), 'NX'], ['INCR', k]]);
      return int(n);
    },
    async get(key, windowId) {
      const [v] = await pipeline([['GET', storeKey(key, windowId)]]);
      if (v === null) return 0;
      if (typeof v !== 'string' || !/^\d{1,15}$/.test(v)) throw new Error('rate-limit store: bad reply');
      return Number(v);
    },
  };
}

const failing = () => { const e = async () => { throw new Error('rate-limit store misconfigured'); }; return { hit: e, get: e }; };

/** Every secret in the link key sets (WEB-056). Tolerates a missing or malformed value: the handler answers 503 for that itself. */
export const linkSecrets = (linkKeys) => Object.values(linkKeys ?? {}).flatMap((set) => Object.values(set?.secrets ?? {}));

/** PUBLIC_RATE_LIMIT_STORE_URL, PUBLIC_RATE_LIMIT_STORE_TOKEN, PUBLIC_RATE_LIMIT_KEY_SECRET. None set: null (the caller keeps the
 * per-instance memory default). All valid: a shared store. Partly set or invalid, or a key secret that is also one of `linkKeys`'
 * signing secrets: a store that always fails (fail closed), plus one error event with no values in it. Surrounding whitespace
 * (a pasted line break) is trimmed, after the "none set" check so blank values never fall back to memory. */
export function storeFromEnv(env, logger = console, linkKeys = null) {
  const raw = [env.PUBLIC_RATE_LIMIT_STORE_URL, env.PUBLIC_RATE_LIMIT_STORE_TOKEN, env.PUBLIC_RATE_LIMIT_KEY_SECRET];
  if (raw.every((v) => !v)) return null;
  const [url, token, keySecret] = raw.map((v) => v?.trim());
  try {
    if (linkSecrets(linkKeys).includes(keySecret)) throw new Error('rate-limit store: key secret reuses a link secret');
    return restStore({ url, token, keySecret });
  } catch {
    try { logger.error('public_pages_rate_limit_store_misconfigured'); } catch { /* logging never stops the cold start */ }
    return failing();
  }
}
