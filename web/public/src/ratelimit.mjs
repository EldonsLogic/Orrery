// Fixed-window rate limiter with an injectable store and clock.
// The default store is per-instance memory: it slows abuse on one instance only. Before real links are sent the limit is
// met by a platform WAF rate rule, with or without a shared store (README "Needs before go-live"). Stores may be async: check() awaits them.
export const LIMITS = Object.freeze({
  pay: { limit: 20, windowSeconds: 60 },
  unsubscribe: { limit: 20, windowSeconds: 60 },
  accept: { limit: 20, windowSeconds: 60 },
  // Reads (GET, HEAD: previews, link scanners) and actions (POST) have separate per-ref budgets, so previews can never use up
  // the person's first POST.
  payRead: { limit: 20, windowSeconds: 60 },
  unsubscribeRead: { limit: 20, windowSeconds: 60 },
  acceptRead: { limit: 20, windowSeconds: 60 },
  store: { limit: 120, windowSeconds: 60 },
  invalid: { limit: 10, windowSeconds: 60 }, // failed token checks per client; once full, pay and accept refuse before verifying
});

const MAX_ENTRIES = 10000;

/** Bounded in-memory counters. When full, the oldest entries are evicted (stale windows first), never new clients refused:
 * a flood can only reset other clients' counters on this instance, it cannot lock them out. */
export function memoryStore(maxEntries = MAX_ENTRIES) {
  const m = new Map();
  return {
    hit(key, windowId) {
      const k = `${key}|${windowId}`;
      if (!m.has(k) && m.size >= maxEntries) {
        const suffix = `|${windowId}`;
        for (const old of m.keys()) if (!old.endsWith(suffix)) m.delete(old);
        // batch eviction (10%) so a flood of new keys does not pay a full scan per request
        const drop = Math.max(1, Math.floor(maxEntries / 10));
        for (let i = 0; i < drop && m.size >= maxEntries; i++) m.delete(m.keys().next().value);
        while (m.size >= maxEntries) m.delete(m.keys().next().value);
      }
      const n = (m.get(k) ?? 0) + 1;
      m.set(k, n);
      return n;
    },
    get(key, windowId) { return m.get(`${key}|${windowId}`) ?? 0; },
    size: () => m.size,
  };
}

/** A store must answer a whole number; anything else is a store fault (thrown, so the handler's failure modes apply) rather than
 * a count: undefined or NaN would otherwise refuse everyone (check) or switch the guessing brake off (isFull). */
function count(n) {
  if (!Number.isSafeInteger(n) || n < 0) throw new Error('rate-limit store returned a bad count');
  return n;
}

/** Returns { allowed, retryAfter } and counts the hit. Async so a network store can be injected without changing callers. */
export async function check(store, bucket, clientId, now = () => Date.now()) {
  const rule = LIMITS[bucket];
  if (!rule) throw new Error('unknown bucket');
  const sec = Math.floor(now() / 1000);
  const windowId = Math.floor(sec / rule.windowSeconds);
  const n = count(await store.hit(`${bucket}|${clientId}`, windowId, rule.windowSeconds)); // window length lets a shared store set expiry
  return { allowed: n <= rule.limit, retryAfter: (windowId + 1) * rule.windowSeconds - sec };
}

/** Like check() but counts nothing: is this client already over the bucket's limit? Needs store.get (the memory store has it). */
export async function isFull(store, bucket, clientId, now = () => Date.now()) {
  const rule = LIMITS[bucket];
  if (!rule) throw new Error('unknown bucket');
  const sec = Math.floor(now() / 1000);
  const windowId = Math.floor(sec / rule.windowSeconds);
  const n = count(await store.get(`${bucket}|${clientId}`, windowId));
  return n >= rule.limit ? { full: true, retryAfter: (windowId + 1) * rule.windowSeconds - sec } : { full: false };
}

/** IPv6 clients are keyed on their /64 (one subscriber or attacker holds a whole /64, so exact addresses are free to rotate).
 * IPv4-mapped IPv6 is keyed as the IPv4 address. Returns null for anything that is not an IP literal. */
export function normaliseIp(raw) {
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(raw)) return raw.split('.').every((o) => Number(o) <= 255) ? raw : null;
  if (!/^[0-9a-fA-F:.]{2,45}$/.test(raw) || !raw.includes(':')) return null;
  const mapped = /^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$/i.exec(raw);
  if (mapped) return normaliseIp(mapped[1]);
  const hexMapped = /^(?:0{1,4}:){5}ffff:([0-9a-f]{1,4}):([0-9a-f]{1,4})$/i.exec(raw) ?? /^::ffff:([0-9a-f]{1,4}):([0-9a-f]{1,4})$/i.exec(raw);
  if (hexMapped) { const a = parseInt(hexMapped[1], 16); const b = parseInt(hexMapped[2], 16); return `${a >> 8}.${a & 255}.${b >> 8}.${b & 255}`; }
  if (raw.includes('.')) return null;
  const halves = raw.split('::');
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(':') : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(':') : [];
  if (halves.length === 1 ? head.length !== 8 : head.length + tail.length > 7) return null;
  const groups = halves.length === 1 ? head : [...head, ...Array(8 - head.length - tail.length).fill('0'), ...tail];
  if (!groups.every((g) => /^[0-9a-fA-F]{1,4}$/.test(g))) return null;
  return `${groups.slice(0, 4).map((g) => parseInt(g, 16).toString(16)).join(':')}::/64`;
}

/** Client id from the header the platform sets itself (Vercel overwrites x-vercel-forwarded-for; a caller cannot choose it).
 * x-forwarded-for is not trusted. Unknown clients share one strict bucket (no higher limit: on the real host the header is always present, so a missing one is a misdeployment, and the handler logs it). */
export function clientId(request) {
  const first = (request.headers.get('x-vercel-forwarded-for') ?? '').split(',')[0].trim();
  return normaliseIp(first) ?? 'unknown';
}
