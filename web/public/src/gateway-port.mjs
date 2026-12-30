// Gateway port (WEB-061): the public pages port (contract in handler.mjs) as signed HTTPS calls to the gateway adapter.
// Wire rules, signature text and answer shapes: README, "Gateway wire rules". Every fault throws, so the page answers 503:
// an outage is never `ok` and never `unknown`. Error texts are fixed strings with no url, ref, nonce or secret in them.
import { createHash, createHmac, randomBytes } from 'node:crypto';
import { readLimited } from './handler.mjs';
import { linkSecrets } from './sharedstore.mjs';
import { isRevision, KID, MIN_SECRET, NONCE, REF, SECRET } from './tokens.mjs';

export const PATH_PREFIX = '/public-links/v1/';
const MAX_ANSWER = 8192;
const SLUG = /^[a-z0-9-]{1,48}$/;
const AT = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const text = (max) => (v) => typeof v === 'string' && v.length > 0 && v.length <= max;

// Per operation: the statuses the gateway may answer, and the fields that come with `ok` (every other status carries none).
const ANSWERS = {
  'pay-start': { statuses: ['ok', 'used', 'pending', 'unknown'], ok: { redirect_url: (v) => text(2048)(v) && v.startsWith('https://') } },
  unsubscribe: { statuses: ['ok', 'used', 'unknown'], ok: {} },
  'accept-document': { statuses: ['ok', 'unknown'], ok: { title: text(300), version: isRevision } },
  accept: { statuses: ['ok', 'used', 'unknown', 'stale'], ok: {} },
  storefront: { statuses: ['ok', 'unknown'], ok: { slug: (v, sent) => v === sent.slug } },
};

const fault = (what) => new Error(`gateway port: ${what}`);
const need = (ok) => { if (!ok) throw fault('bad argument'); };
const matches = (re, v) => typeof v === 'string' && re.test(v);

/** The signature header value: HMAC-SHA256 (key: the secret's characters as UTF-8, not decoded) over six lines, base64url. */
export function signature(secret, { method, path, time, requestId, body }) {
  const bodyHash = createHash('sha256').update(body, 'utf8').digest('hex');
  return `v1=${createHmac('sha256', secret).update(['seshna-public-port-v1', method, path, time, requestId, bodyHash].join('\n')).digest('base64url')}`;
}

function checked(op, sent, requestId, raw) {
  let a;
  try { a = JSON.parse(raw); } catch { a = null; }
  if (!a || typeof a !== 'object' || Array.isArray(a)) throw fault('bad answer');
  const { statuses, ok } = ANSWERS[op];
  const fields = a.status === 'ok' ? ok : {};
  const allowed = ['request_id', 'status', ...Object.keys(fields)];
  const keys = Object.keys(a);
  if (a.request_id !== requestId || !statuses.includes(a.status) || keys.length !== allowed.length || !keys.every((k) => allowed.includes(k))
    || !Object.entries(fields).every(([k, valid]) => valid(a[k], sent))) throw fault('bad answer');
  return a;
}

/**
 * { url (https origin, nothing after it), keyId, secret (43+ base64url chars), fetch?, now?, timeoutMs? } -> the port of handler.mjs.
 * allowLoopback: http to 127.0.0.1 or [::1], for tests only; gatewayPortFromEnv never sets it. timeoutMs covers the whole exchange.
 * No retry: a call that timed out may have taken effect, and the visitor's next try then gets `used`.
 */
export function createGatewayPort({ url, keyId, secret, fetch: send = globalThis.fetch, now = () => Date.now(), timeoutMs = 5000, allowLoopback = false }) {
  let base;
  try { base = new URL(url); } catch { throw fault('bad url'); }
  const loopback = allowLoopback && base.protocol === 'http:' && ['127.0.0.1', '[::1]'].includes(base.hostname);
  if ((base.protocol !== 'https:' && !loopback) || base.href !== `${base.origin}/`) throw fault('url must be an https origin');
  if (!matches(KID, keyId)) throw fault('bad key id');
  if (!matches(SECRET, secret) || secret.length < MIN_SECRET) throw fault('bad secret');
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30_000) throw fault('bad timeout');

  async function call(op, sent) {
    const path = `${PATH_PREFIX}${op}`;
    const body = JSON.stringify(sent);
    const time = String(Math.floor(now() / 1000));
    const requestId = randomBytes(16).toString('base64url');
    let res;
    try {
      res = await send(`${base.origin}${path}`, {
        method: 'POST',
        headers: {
          'content-type': 'application/json',
          'x-seshna-key-id': keyId,
          'x-seshna-time': time,
          'x-seshna-request-id': requestId,
          'x-seshna-signature': signature(secret, { method: 'POST', path, time, requestId, body }),
        },
        body,
        redirect: 'error', // a followed 307 would hand the signed request to another host
        signal: globalThis.AbortSignal.timeout(timeoutMs),
      });
    } catch { throw fault('no answer'); }
    if (res.status !== 200 || !/^application\/json\s*(;|$)/i.test(res.headers.get('content-type') ?? '')) {
      res.body?.cancel().catch(() => {}); // frees the connection; the text of a refusal is never read
      throw fault('refused');
    }
    const raw = await readLimited(res, MAX_ANSWER); // null: too large, cut off or timed out
    if (raw === null) throw fault('unreadable answer');
    return checked(op, sent, requestId, raw);
  }

  return {
    async payStart(ref, nonce) {
      need(matches(REF, ref) && matches(NONCE, nonce));
      const a = await call('pay-start', { ref, nonce });
      return a.status === 'ok' ? { status: 'ok', redirectUrl: a.redirect_url } : { status: a.status };
    },
    async unsubscribe(ref, nonce) {
      need(matches(REF, ref) && matches(NONCE, nonce));
      return { status: (await call('unsubscribe', { ref, nonce })).status };
    },
    async acceptDocument(ref) {
      need(matches(REF, ref));
      const a = await call('accept-document', { ref });
      return a.status === 'ok' ? { title: a.title, version: a.version } : null;
    },
    // kid may be missing (the conformance suite sends none): it then travels as null, so the shape on the wire is always the same.
    async accept(ref, nonce, { at, docVersion, locale, kid = null }) {
      need(matches(REF, ref) && matches(NONCE, nonce) && matches(AT, at) && isRevision(docVersion) && ['ar', 'en'].includes(locale) && (kid === null || matches(KID, kid)));
      return { status: (await call('accept', { ref, nonce, at, doc_version: docVersion, locale, link_kid: kid })).status };
    },
    async storefront(slug) {
      need(matches(SLUG, slug));
      const a = await call('storefront', { slug });
      return a.status === 'ok' ? { slug: a.slug } : null;
    },
  };
}

/** PUBLIC_GATEWAY_URL, PUBLIC_GATEWAY_KEY_ID, PUBLIC_GATEWAY_SECRET. None set: null (every route answers 503). Partly set, invalid, or a
 * secret that is also a link key or a rate-limit secret: null plus one error event with no values in it. A deploy that names the
 * preview adapter never gets this port either, so a refused opt-in stays a 503. */
export function gatewayPortFromEnv(env, logger = console, linkKeys = null) {
  const raw = [env.PUBLIC_GATEWAY_URL, env.PUBLIC_GATEWAY_KEY_ID, env.PUBLIC_GATEWAY_SECRET];
  if (env.PUBLIC_PREVIEW_ADAPTER !== undefined || raw.every((v) => !v)) return null;
  const [url, keyId, secret] = raw.map((v) => v?.trim());
  try {
    if ([...linkSecrets(linkKeys), env.PUBLIC_RATE_LIMIT_KEY_SECRET?.trim(), env.PUBLIC_RATE_LIMIT_STORE_TOKEN?.trim()].includes(secret)) throw fault('secret reused');
    return createGatewayPort({ url, keyId, secret });
  } catch {
    try { logger.error('public_pages_gateway_port_misconfigured'); } catch { /* logging never stops the cold start */ }
    return null;
  }
}
