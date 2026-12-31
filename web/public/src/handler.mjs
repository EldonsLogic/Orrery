// Request handler for the public pages: Web-standard Request in, Response out, no framework, no cookies.
// Routes: /pay/:token, /unsubscribe/:token, /accept/:token (GET shows a confirm page, POST acts), /store/:slug.
// Everything that touches tenant data goes through `port`; without a port every route fails closed (503).
import { Buffer } from 'node:buffer';
import { clearTimeout, setTimeout } from 'node:timers';
import { check, clientId, isFull, memoryStore } from './ratelimit.mjs';
import { pickLocale } from './i18n.mjs';
import { confirmPage, donePage, errorPage, storePage } from './render.mjs';
import { isRevision, signConfirmation, verifyConfirmation, verifyToken } from './tokens.mjs';

const CSP_BASE = "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'";
const SECURITY = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'no-store',
  // same-origin, not no-referrer: under no-referrer browsers send `Origin: null` on form POSTs, which the origin check must refuse.
  // same-origin still sends no Referer to other sites, so the token in the URL does not leak.
  'referrer-policy': 'same-origin',
  'x-content-type-options': 'nosniff',
  'x-robots-tag': 'noindex, nofollow',
  'x-frame-options': 'DENY',
  'content-security-policy': CSP_BASE,
};
const HOSTNAME = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/;
/** Pay routes only: Chrome applies form-action to the 303 target, so the configured provider hosts (exact, https, no wildcard) are named. */
export const payCsp = (hosts = []) => CSP_BASE.replace("form-action 'self'", `form-action 'self'${hosts.filter((h) => HOSTNAME.test(h)).map((h) => ` https://${h}`).join('')}`);
const MAX_BODY = 1024;

/** Reads at most `max` bytes of the body of a Request or Response (chunked bodies have no Content-Length); null if larger or unreadable. */
export async function readLimited(request, max) {
  if (!request.body) return '';
  const reader = request.body.getReader();
  const chunks = [];
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > max) { await reader.cancel().catch(() => {}); return null; }
      chunks.push(value);
    }
  } catch { return null; }
  return Buffer.concat(chunks).toString('utf8');
}
const TOKEN_ROUTE = /^\/(pay|unsubscribe|accept)\/([A-Za-z0-9_.-]{1,512})\/?$/;
const STORE_ROUTE = /^\/store\/([a-z0-9-]{1,48})\/?$/;

/** Only https URLs on an allow-listed payment host, default port only (deps.payHosts); an empty list refuses every redirect.
 * Returns the parsed URL's href, so the string that was checked is the string sent in Location; null if refused. */
function payRedirectTarget(u, hosts = []) {
  try {
    const x = new URL(u);
    return x.protocol === 'https:' && !x.username && !x.password && x.port === '' && hosts.includes(x.hostname) ? x.href : null;
  } catch { return null; }
}

const html = (status, body, extra = {}) => new Response(body, { status, headers: { ...SECURITY, ...extra } });

/**
 * deps: { keys, port, payHosts: string[], store?, storeTimeoutMs?, now?, logger?, production? }
 * store: { hit(key, windowId, windowSeconds), get(key, windowId) }, sync or async (memory default; sharedstore.mjs for a shared one).
 *   A store error, a bad count or no answer within storeTimeoutMs (default 300) fails closed (503) except for unsubscribe.
 * logger.error receives stable event names only (alarm on them on the host): public_pages_client_address_missing,
 *   public_pages_rate_limit_store_error, public_pages_pay_redirect_refused (the port gave a payment address that is not allowed). Each is logged at most once a minute per instance, never with the raw error.
 * port (gateway-port.mjs, the signed client of the gateway adapter):
 *   payStart(ref, nonce)    -> { status: 'ok', redirectUrl } | { status: 'used' | 'pending' | 'unknown' }
 *       Must be idempotent until the invoice is paid (same or a fresh provider session for a repeat call, so Back or a double
 *       click does not lock the payer out). 'used' only when the invoice is already paid (409, "already paid"). An unfinished
 *       checkout is resumed with 'ok'; 'pending' only when a submitted payment is still being confirmed and no session can be
 *       started (409 with Retry-After, "being processed, try again shortly"); never 'used' for it.
 *   unsubscribe(ref, nonce) -> { status: 'ok' | 'used' | 'unknown' }   ('used' and 'unknown' are both shown as done: a person who opts out is
 *       never told it failed; the port must log or alert on 'unknown' (gateway-port.mjs does), or a routing bug would say 'unsubscribed' when it is not)
 *   acceptDocument(ref)     -> { title, version } | null   (the document this link asks the person to accept, shown on the page; version is an immutable revision id)
 *   accept(ref, nonce, { at, docVersion, locale, kid }) -> { status: 'ok' | 'used' | 'unknown' | 'stale' }
 *       docVersion is the immutable revision id shown on the page (a changed text is a new id, never an edit); this package has already
 *       verified a confirmation tying it to (ref, nonce) as issued by the confirm page. The port must still refuse ('stale') if it is no longer current.
 *       kid is the id of the key that signed the link, recorded so a leak review can list what a leaked key accepted (ADR-0119).
 *   storefront(slug)        -> object | null
 */
export function createHandler(rawDeps) {
  // One validated list for both the CSP form-action and the redirect check, so they cannot disagree.
  const deps = { ...rawDeps, payHosts: (rawDeps.payHosts ?? []).map((h) => String(h).trim().toLowerCase()).filter((h) => HOSTNAME.test(h)) };
  if (deps.production && deps.port?.synthetic) deps.port = null; // the preview adapter (preview.mjs) never serves production
  const logger = deps.logger ?? console;
  const store = deps.store ?? memoryStore();
  const now = deps.now ?? (() => Date.now());
  const timeoutMs = deps.storeTimeoutMs ?? 300;
  const lastAlarm = new Map();
  const alarm = (event) => { // throttled so a flood cannot flood the logs; the host alert rule fires on a single event
    const t = now();
    if (t - (lastAlarm.get(event) ?? -Infinity) < 60_000) return;
    lastAlarm.set(event, t);
    try { logger.error(event); } catch { /* logging never changes a response */ }
  };
  const bounded = (fn) => {
    let timer;
    const timeout = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('rate-limit store timeout')), timeoutMs); });
    return Promise.race([Promise.resolve().then(fn), timeout]).finally(() => clearTimeout(timer));
  };

  return async function handle(request) {
    const url = new URL(request.url);
    const locale = pickLocale(url.searchParams.get('lang'));
    const path = url.pathname;
    let err = (status, key, extra) => html(status, errorPage(locale, key, path), extra);
    const limited = (retryAfter) => err(429, 'tooManyRequests', { 'retry-after': String(retryAfter) });

    const method = request.method;
    if (method !== 'GET' && method !== 'HEAD' && method !== 'POST') return err(405, 'badRequest', { allow: 'GET, HEAD, POST' });
    const cid = clientId(request);
    // A missing platform header on the real host is a misdeployment (for example a proxy in front); such requests share one strict bucket.
    if (cid === 'unknown' && deps.production) alarm('public_pages_client_address_missing');
    // A rate-limit store error, bad count or timeout fails closed (503), except where `failOpen` is set: a legal opt-out is never
    // blocked by our own limiter.
    const rl = async (failOpen, fn) => {
      try { return await bounded(fn); } catch { alarm('public_pages_rate_limit_store_error'); return failOpen ? { allowed: true, full: false } : { error: true }; }
    };

    const storeMatch = STORE_ROUTE.exec(path);
    if (storeMatch) {
      if (method === 'POST') return err(405, 'badRequest', { allow: 'GET, HEAD' });
      const lim = await rl(false, () => check(store, 'store', cid, now));
      if (lim.error) return err(503, 'unavailable');
      if (!lim.allowed) return limited(lim.retryAfter);
      if (!deps.port) return err(503, 'unavailable');
      let shop;
      try { shop = await deps.port.storefront(storeMatch[1]); } catch { return err(503, 'unavailable'); }
      return shop ? html(200, storePage(locale, path)) : err(404, 'notFound');
    }

    const m = TOKEN_ROUTE.exec(path);
    if (!m) return err(404, 'notFound');
    const [, kind, token] = m;

    const csp = kind === 'pay' ? { 'content-security-policy': payCsp(deps.payHosts) } : {};
    const page = (status, body) => html(status, body, csp);
    err = (status, key, extra) => html(status, errorPage(locale, key, path), { ...csp, ...extra });

    if (method === 'POST') {
      // A browser form POST from our own page carries Origin = our origin (policy same-origin). `Origin: null` (opaque origins,
      // sandboxed frames, no-referrer pages) and every other origin are refused. No Origin: allowed only if Sec-Fetch-Site is
      // same-origin or none or absent (no cookies, no ambient authority, the token is the capability).
      const origin = request.headers.get('origin');
      const site = request.headers.get('sec-fetch-site');
      if (site && !['same-origin', 'none'].includes(site)) return err(403, 'badRequest');
      if (origin !== null && origin !== url.origin) return err(403, 'badRequest');
    }

    // Order: (1) a client that already failed too many token checks is refused before any verifying (pay and accept only: this is what
    // slows guessing; unsubscribe is never refused by address), (2) verify (one HMAC), (3) a failed token counts against the address,
    // (4) a verified token is limited per ref, never per address, so shared addresses (mail scanners, carrier NAT) cannot block a person.
    if (kind !== 'unsubscribe') {
      const full = await rl(false, () => isFull(store, 'invalid', cid, now));
      if (full.error) return err(503, 'unavailable');
      if (full.full) return limited(full.retryAfter);
    }
    let v;
    try { v = verifyToken(deps.keys, token, kind, now); } catch { return err(503, 'unavailable'); }
    if (!v.ok) {
      const bad = await rl(kind === 'unsubscribe', () => check(store, 'invalid', cid, now));
      if (bad.error) return err(503, 'unavailable');
      if (!bad.allowed) return limited(bad.retryAfter);
      return err(v.reason === 'expired' ? 410 : 400, v.reason === 'expired' ? 'expiredLink' : 'invalidLink');
    }
    const perRef = await rl(kind === 'unsubscribe', () => check(store, method === 'POST' ? kind : `${kind}Read`, `ref:${v.ref}`, now));
    if (perRef.error) return err(503, 'unavailable');
    if (!perRef.allowed) return limited(perRef.retryAfter);
    if (!deps.port) return err(503, 'unavailable');

    if (method !== 'POST') {
      let doc = null;
      if (kind === 'accept') {
        try { doc = await deps.port.acceptDocument(v.ref); } catch { return err(503, 'unavailable'); }
        if (doc === null) return err(400, 'invalidLink'); // only null means "no such document"
        // Anything else that is not a well-formed document (false, 0, '', undefined, a bad revision) is a port fault (503),
        // checked with the proof's own revision rule before signing.
        if (typeof doc !== 'object' || typeof doc.title !== 'string' || !isRevision(doc.version)) return err(503, 'unavailable');
      }
      const proof = doc ? signConfirmation(deps.keys, { ref: v.ref, nonce: v.nonce, rev: doc.version }) : null;
      return page(200, confirmPage(locale, kind, path, doc, proof)); // HEAD gets the same headers; Response drops the body
    }

    let docVersion;
    if (kind === 'accept') {
      if (Number(request.headers.get('content-length') ?? 0) > MAX_BODY) return err(400, 'badRequest');
      const raw = await readLimited(request, MAX_BODY);
      const fields = raw === null ? null : new URLSearchParams(raw);
      docVersion = fields?.get('v');
      // The revision must carry the proof our confirm page issued for this ref and nonce; an edited or invented version is refused before the port.
      let proven = false;
      try { proven = Boolean(docVersion) && verifyConfirmation(deps.keys, fields.get('c'), { ref: v.ref, nonce: v.nonce, rev: docVersion }); } catch { return err(503, 'unavailable'); }
      if (!proven) return err(400, 'badRequest');
    }

    try {
      if (kind === 'pay') {
        const r = await deps.port.payStart(v.ref, v.nonce);
        const target = r.status === 'ok' ? payRedirectTarget(r.redirectUrl, deps.payHosts) : null;
        if (target) return new Response(null, { status: 303, headers: { ...SECURITY, ...csp, location: target } });
        if (r.status === 'ok') { alarm('public_pages_pay_redirect_refused'); return err(503, 'unavailable'); }
        if (r.status === 'used') return err(409, 'payUsed');
        if (r.status === 'pending') return err(409, 'payPending', { 'retry-after': '60' });
        return err(400, 'invalidLink');
      }
      const r = kind === 'unsubscribe' ? await deps.port.unsubscribe(v.ref, v.nonce) : await deps.port.accept(v.ref, v.nonce, { at: new Date(now()).toISOString(), docVersion, locale, kid: v.kid });
      if (r.status === 'ok' || (kind === 'unsubscribe' && (r.status === 'used' || r.status === 'unknown'))) return page(200, donePage(locale, kind, path));
      if (r.status === 'stale') return err(409, 'staleDocument');
      if (r.status === 'used') return err(409, 'alreadyDone');
      return err(400, 'invalidLink');
    } catch {
      return err(503, 'unavailable');
    }
  };
}
