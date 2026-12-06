// Request handler for the public pages: Web-standard Request in, Response out, no framework, no cookies.
// Routes: /pay/:token, /unsubscribe/:token, /accept/:token (GET shows a confirm page, POST acts), /store/:slug.
// Everything that touches tenant data goes through `port`; without a port every route fails closed (503).
import { check, clientId, memoryStore } from './ratelimit.mjs';
import { pickLocale } from './i18n.mjs';
import { confirmPage, donePage, errorPage, storePage } from './render.mjs';
import { verifyToken } from './tokens.mjs';

const SECURITY = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'no-store',
  'referrer-policy': 'no-referrer',
  'x-content-type-options': 'nosniff',
  'x-robots-tag': 'noindex, nofollow',
  'x-frame-options': 'DENY',
  'content-security-policy': "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
};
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
 *   accept(ref, nonce, { at }) -> { status: 'ok' | 'used' | 'unknown' }
 *   storefront(slug)        -> object | null
 */
export function createHandler(deps) {
  const store = deps.store ?? memoryStore();
  const now = deps.now ?? (() => Date.now());

  return async function handle(request) {
    const url = new URL(request.url);
    const locale = pickLocale(url.searchParams.get('lang'));
    const path = url.pathname;
    const err = (status, key, extra) => html(status, errorPage(locale, key, path), extra);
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

    if (method === 'POST') {
      const origin = request.headers.get('origin');
      if (origin ? origin !== url.origin : !['same-origin', 'none'].includes(request.headers.get('sec-fetch-site') ?? 'none')) return err(403, 'badRequest');
    }

    let v;
    try { v = verifyToken(deps.keys, token, kind, now); } catch { return err(503, 'unavailable'); }
    if (!v.ok) {
      const bad = check(store, 'invalid', cid, now);
      if (!bad.allowed) return limited(bad.retryAfter);
      return err(v.reason === 'expired' ? 410 : 400, v.reason === 'expired' ? 'expiredLink' : 'invalidLink');
    }
    if (!deps.port) return err(503, 'unavailable');

    if (method !== 'POST') return html(200, confirmPage(locale, kind, path)); // HEAD gets the same headers; Response drops the body

    try {
      if (kind === 'pay') {
        const r = await deps.port.payStart(v.ref, v.nonce);
        if (r.status === 'ok' && payHostAllowed(r.redirectUrl, deps.payHosts)) {
          return new Response(null, { status: 303, headers: { ...SECURITY, location: r.redirectUrl } });
        }
        return err(r.status === 'ok' ? 503 : 400, r.status === 'ok' ? 'unavailable' : 'invalidLink');
      }
      const r = kind === 'unsubscribe' ? await deps.port.unsubscribe(v.ref, v.nonce) : await deps.port.accept(v.ref, v.nonce, { at: new Date(now()).toISOString() });
      if (r.status === 'ok' || (kind === 'unsubscribe' && r.status === 'used')) return html(200, donePage(locale, kind, path));
      return err(400, 'invalidLink');
    } catch {
      return err(503, 'unavailable');
    }
  };
}
