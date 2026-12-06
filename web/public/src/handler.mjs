// Request handler for the public pages: Web-standard Request in, Response out, no framework, no cookies.
// Routes: /pay/:token, /unsubscribe/:token, /accept/:token (GET shows a confirm page, POST acts), /store/:slug.
// Everything that touches tenant data goes through `port`; without a port every route fails closed (503).
import { Buffer } from 'node:buffer';
import { check, clientId, memoryStore } from './ratelimit.mjs';
import { pickLocale } from './i18n.mjs';
import { confirmPage, donePage, errorPage, storePage } from './render.mjs';
import { verifyToken } from './tokens.mjs';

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

/** Reads at most `max` bytes of the body (chunked bodies have no Content-Length); null if larger or unreadable. */
async function readLimited(request, max) {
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

/** Only https URLs on an allow-listed payment host (deps.payHosts); an empty list refuses every redirect. */
function payHostAllowed(u, hosts = []) {
  try { const x = new URL(u); return x.protocol === 'https:' && !x.username && hosts.includes(x.hostname); } catch { return false; }
}

const html = (status, body, extra = {}) => new Response(body, { status, headers: { ...SECURITY, ...extra } });

/**
 * deps: { keys, port, payHosts: string[], store?, now? }
 * port (supplied by the gateway adapter, never by this package):
 *   payStart(ref, nonce)    -> { status: 'ok', redirectUrl } | { status: 'used' | 'unknown' }
 *   unsubscribe(ref, nonce) -> { status: 'ok' | 'used' | 'unknown' }   ('used' is shown as done: unsubscribing is idempotent)
 *   acceptDocument(ref)     -> { title, version } | null   (the document this link asks the person to accept, shown on the page)
 *   accept(ref, nonce, { at, docVersion, locale }) -> { status: 'ok' | 'used' | 'unknown' | 'stale' }
 *       docVersion is the version shown on the page; the port must refuse ('stale') if it is no longer the current one.
 *   storefront(slug)        -> object | null
 */
export function createHandler(rawDeps) {
  const deps = { ...rawDeps, payHosts: (rawDeps.payHosts ?? []).map((h) => String(h).trim().toLowerCase()) };
  const store = deps.store ?? memoryStore();
  const now = deps.now ?? (() => Date.now());

  return async function handle(request) {
    const url = new URL(request.url);
    const locale = pickLocale(url.searchParams.get('lang'));
    const path = url.pathname;
    let err = (status, key, extra) => html(status, errorPage(locale, key, path), extra);
    const limited = (retryAfter) => err(429, 'tooManyRequests', { 'retry-after': String(retryAfter) });

    const method = request.method;
    if (method !== 'GET' && method !== 'HEAD' && method !== 'POST') return err(405, 'badRequest', { allow: 'GET, HEAD, POST' });
    const cid = clientId(request);

    const storeMatch = STORE_ROUTE.exec(path);
    if (storeMatch) {
      if (method === 'POST') return err(405, 'badRequest', { allow: 'GET, HEAD' });
      const rl = check(store, 'store', cid, now);
      if (!rl.allowed) return limited(rl.retryAfter);
      if (!deps.port) return err(503, 'unavailable');
      let shop;
      try { shop = await deps.port.storefront(storeMatch[1]); } catch { return err(503, 'unavailable'); }
      return shop ? html(200, storePage(locale, path)) : err(404, 'notFound');
    }

    const m = TOKEN_ROUTE.exec(path);
    if (!m) return err(404, 'notFound');
    const [, kind, token] = m;

    const rl = check(store, kind, cid, now);
    if (!rl.allowed) return limited(rl.retryAfter);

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

    let v;
    try { v = verifyToken(deps.keys, token, kind, now); } catch { return err(503, 'unavailable'); }
    if (!v.ok) {
      const bad = check(store, 'invalid', cid, now);
      if (!bad.allowed) return limited(bad.retryAfter);
      return err(v.reason === 'expired' ? 410 : 400, v.reason === 'expired' ? 'expiredLink' : 'invalidLink');
    }
    if (!deps.port) return err(503, 'unavailable');

    if (method !== 'POST') {
      let doc = null;
      if (kind === 'accept') {
        try { doc = await deps.port.acceptDocument(v.ref); } catch { return err(503, 'unavailable'); }
        if (!doc || typeof doc.title !== 'string' || typeof doc.version !== 'string' || !doc.version) return err(400, 'invalidLink');
      }
      return page(200, confirmPage(locale, kind, path, doc)); // HEAD gets the same headers; Response drops the body
    }

    let docVersion;
    if (kind === 'accept') {
      if (Number(request.headers.get('content-length') ?? 0) > MAX_BODY) return err(400, 'badRequest');
      const raw = await readLimited(request, MAX_BODY);
      docVersion = raw === null ? null : new URLSearchParams(raw).get('v');
      if (!docVersion) return err(400, 'badRequest');
    }

    try {
      if (kind === 'pay') {
        const r = await deps.port.payStart(v.ref, v.nonce);
        if (r.status === 'ok' && payHostAllowed(r.redirectUrl, deps.payHosts)) {
          return new Response(null, { status: 303, headers: { ...SECURITY, ...csp, location: r.redirectUrl } });
        }
        return err(r.status === 'ok' ? 503 : 400, r.status === 'ok' ? 'unavailable' : 'invalidLink');
      }
      const r = kind === 'unsubscribe' ? await deps.port.unsubscribe(v.ref, v.nonce) : await deps.port.accept(v.ref, v.nonce, { at: new Date(now()).toISOString(), docVersion, locale });
      if (r.status === 'ok' || (kind === 'unsubscribe' && r.status === 'used')) return page(200, donePage(locale, kind, path));
      if (r.status === 'stale') return err(409, 'staleDocument');
      return err(400, 'invalidLink');
    } catch {
      return err(503, 'unavailable');
    }
  };
}
