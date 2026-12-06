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

export function memoryStore() {
  const m = new Map();
  return {
    hit(key, windowId) {
      const k = `${key}|${windowId}`;
      const n = (m.get(k) ?? 0) + 1;
      m.set(k, n);
      if (m.size > 10000) for (const old of m.keys()) { if (!old.endsWith(`|${windowId}`)) m.delete(old); }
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

/** Client id from the platform's forwarded header; unknown clients share one strict bucket. */
export function clientId(request) {
  const xff = request.headers.get('x-forwarded-for') ?? '';
  const first = xff.split(',')[0].trim();
  return /^[0-9a-fA-F:.]{3,45}$/.test(first) ? first : 'unknown';
}
