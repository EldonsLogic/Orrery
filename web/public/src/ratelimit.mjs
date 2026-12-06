// Fixed-window rate limiter with an injectable store and clock.
// The default store is per-instance memory: it slows abuse on one instance only. A shared store
// (one counter across instances) is a deployment need, listed in README "Needs before go-live".
export const LIMITS = Object.freeze({
  pay: { limit: 20, windowSeconds: 60 },
  unsubscribe: { limit: 20, windowSeconds: 60 },
  accept: { limit: 20, windowSeconds: 60 },
  store: { limit: 120, windowSeconds: 60 },
  invalid: { limit: 10, windowSeconds: 60 }, // failed token checks per client, to slow guessing
});

const MAX_ENTRIES = 10000;

export function memoryStore() {
  const m = new Map();
  return {
    hit(key, windowId) {
      const k = `${key}|${windowId}`;
      const n = (m.get(k) ?? 0) + 1;
      if (m.size >= MAX_ENTRIES && !m.has(k)) {
        for (const old of m.keys()) if (!old.endsWith(`|${windowId}`)) m.delete(old);
        if (m.size >= MAX_ENTRIES) return Infinity; // full inside one window: refuse rather than grow
      }
      m.set(k, n);
      return n;
    },
  };
}

/** Returns { allowed, retryAfter } and counts the hit. */
export function check(store, bucket, clientId, now = () => Date.now()) {
  const rule = LIMITS[bucket];
  if (!rule) throw new Error('unknown bucket');
  const sec = Math.floor(now() / 1000);
  const windowId = Math.floor(sec / rule.windowSeconds);
  const n = store.hit(`${bucket}|${clientId}`, windowId);
  return { allowed: n <= rule.limit, retryAfter: (windowId + 1) * rule.windowSeconds - sec };
}

/** Client id from the header the platform sets itself (Vercel overwrites x-vercel-forwarded-for; a caller cannot choose it).
 * x-forwarded-for is not trusted. Unknown clients share one strict bucket. */
export function clientId(request) {
  const first = (request.headers.get('x-vercel-forwarded-for') ?? '').split(',')[0].trim();
  return /^[0-9a-fA-F:.]{3,45}$/.test(first) ? first : 'unknown';
}
