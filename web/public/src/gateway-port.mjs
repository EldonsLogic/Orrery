// Gateway port (WEB-061): the public pages port (contract in handler.mjs) as signed HTTPS calls to the gateway adapter.
// Wire rules, signature text and answer shapes: README, "Gateway wire rules"; why: ADR-0189. Every fault throws, so the page answers
// 503: an outage is never `ok` and never `unknown`. Error texts and log events are fixed strings; the only values in an event are a
// reason code, the operation and our own request id, never a url, ref, nonce, secret, signature, answer or the error itself.
import { createHash, createHmac, randomBytes } from 'node:crypto';
import { readLimited } from './handler.mjs';
import { linkSecrets } from './sharedstore.mjs';
import { isRevision, KID, MIN_SECRET, NONCE, REF, SECRET } from './tokens.mjs';

export const PATH_PREFIX = '/public-links/v1/';
const MAX_ANSWER = 8192;
const PUBLISHED = 'gateway-port-test-vector-secret-not-a-real-key0'; // gateway-port.vectors.json: anyone can read it
const LEAST_CHARACTERS = 16; // different ones in a secret; 32 random bytes as base64url have about 31 and practically never under 16
const SLUG = /^[a-z0-9-]{1,48}$/;
const AT = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
// A person accepts what the title says: no control character or half character, and nothing that turns the
// reading direction around (U+202A to U+202E, U+2066 to U+2069). The direction marks Arabic text uses are fine.
const TITLE = /^[^\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069]+$/u;

// Per operation: the statuses the gateway may answer, and the fields that come with `ok` (every other status carries none).
const ANSWERS = {
  'pay-start': { statuses: ['ok', 'used', 'pending', 'unknown'], ok: { redirect_url: (v) => v.length <= 2048 && v.startsWith('https://') } },
  unsubscribe: { statuses: ['ok', 'used', 'unknown'], ok: {} },
  'accept-document': { statuses: ['ok', 'unknown'], ok: { title: (v) => v.length <= 300 && TITLE.test(v), version: isRevision } },
  accept: { statuses: ['ok', 'used', 'unknown', 'stale'], ok: {} },
  storefront: { statuses: ['ok', 'unknown'], ok: { slug: (v, sent) => v === sent.slug } },
};

/** `reason` is the code for the log event of a call, `setting` the name (never the value) of the setting a deploy has wrong. */
const fault = (what, reason) => Object.assign(new Error(`gateway port: ${what}`), { reason });
const badAnswer = () => fault('bad answer', 'bad_answer');
const matches = (re, v) => typeof v === 'string' && re.test(v);

/** The signature header value: HMAC-SHA256 (key: the secret's characters as UTF-8, not decoded) over seven lines, base64url. */
export function signature(secret, { keyId, method, path, time, requestId, body }) {
  const bodyHash = createHash('sha256').update(body, 'utf8').digest('hex');
  return `v1=${createHmac('sha256', secret).update(['seshna-public-port-v1', keyId, method, path, time, requestId, bodyHash].join('\n')).digest('base64url')}`;
}

function checked(op, sent, requestId, raw) {
  let a;
  try { a = JSON.parse(raw); } catch { throw badAnswer(); }
  if (!a || typeof a !== 'object' || Array.isArray(a)) throw badAnswer();
  const { statuses, ok } = ANSWERS[op];
  const fields = a.status === 'ok' ? ok : {};
  const names = ['request_id', 'status', ...Object.keys(fields)];
  if (a.request_id !== requestId || !statuses.includes(a.status)
    || !Object.entries(fields).every(([k, valid]) => typeof a[k] === 'string' && valid(a[k], sent))) throw badAnswer();
  // Exactly these fields, once each: all of them are there and are strings, so any other field, or one sent twice (JSON.parse keeps the
  // last and says nothing), shows as more strings in the text than two per field. A replacement character means the bytes were not UTF-8 (or the text was already damaged).
  if (raw.match(/"(?:[^"\\]|\\.)*"/g).length !== 2 * names.length || names.some((n) => a[n].includes('\ufffd'))) throw badAnswer();
  return a;
}

/**
 * { url (https origin, nothing after it), keyId, secret (43+ base64url chars), logger?, fetch?, now?, timeoutMs? } -> the port of handler.mjs.
 * allowLoopback: http to 127.0.0.1 or [::1], for tests only; gatewayPortFromEnv never sets it. timeoutMs covers the whole exchange.
 * logger.error gets one line per fault, `public_pages_gateway_fault reason=.. operation=.. request_id=..`, and one per opt-out the
 * gateway does not know, `public_pages_unsubscribe_unknown request_id=..` (the page shows done for it, see handler.mjs).
 * No retry: a call that timed out may have taken effect, and the visitor's next try then gets `used`.
 */
export function createGatewayPort({ url, keyId, secret, logger = console, fetch: send = globalThis.fetch, now = () => Date.now(), timeoutMs = 5000, allowLoopback = false }) {
  let base;
  try { base = new URL(url); } catch { throw fault('bad url'); }
  const loopback = allowLoopback && base.protocol === 'http:' && ['127.0.0.1', '[::1]'].includes(base.hostname);
  if ((base.protocol !== 'https:' && !loopback) || base.href !== `${base.origin}/`) throw fault('url must be an https origin');
  if (!matches(KID, keyId)) throw fault('bad key id');
  if (!matches(SECRET, secret) || secret.length < MIN_SECRET || secret === PUBLISHED || new Set(secret).size < LEAST_CHARACTERS) throw fault('bad secret');
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 30_000) throw fault('bad timeout');

  const log = (line) => { try { logger.error(line); } catch { /* logging never changes an answer */ } };

  async function exchange(op, sent, requestId) {
    const path = `${PATH_PREFIX}${op}`;
    const body = JSON.stringify(sent);
    const time = String(Math.floor(now() / 1000));
    const signal = globalThis.AbortSignal.timeout(timeoutMs);
    let res;
    try {
      res = await send(`${base.origin}${path}`, {
        method: 'POST',
        headers: {
          'content-type': 'application/json',
          'x-seshna-key-id': keyId,
          'x-seshna-time': time,
          'x-seshna-request-id': requestId,
          'x-seshna-signature': signature(secret, { keyId, method: 'POST', path, time, requestId, body }),
        },
        body,
        redirect: 'error', // a followed 307 would hand the signed request to another host
        signal,
      });
    } catch { throw fault('no answer', signal.aborted ? 'timeout' : 'no_answer'); }
    const json = /^application\/json\s*(;|$)/i.test(res.headers.get('content-type') ?? '');
    if (res.status !== 200 || !json) {
      res.body?.cancel().catch(() => {}); // frees the connection; the text of a refusal is never read
      throw fault('refused', res.status !== 200 ? `status_${res.status}` : 'not_json');
    }
    const raw = await readLimited(res, MAX_ANSWER); // null: too large, cut off or timed out
    if (raw === null) throw fault('unreadable answer', signal.aborted ? 'timeout' : 'unreadable_answer');
    return checked(op, sent, requestId, raw);
  }

  async function call(op, valid, sent) {
    const requestId = valid ? randomBytes(16).toString('base64url') : 'none';
    try {
      if (!valid) throw fault('bad argument', 'bad_argument');
      const a = await exchange(op, sent, requestId);
      if (op === 'unsubscribe' && a.status === 'unknown') log(`public_pages_unsubscribe_unknown request_id=${requestId}`);
      return a;
    } catch (e) {
      log(`public_pages_gateway_fault reason=${e.reason ?? 'internal'} operation=${op} request_id=${requestId}`);
      throw e;
    }
  }

  return {
    async payStart(ref, nonce) {
      const a = await call('pay-start', matches(REF, ref) && matches(NONCE, nonce), { ref, nonce });
      return a.status === 'ok' ? { status: 'ok', redirectUrl: a.redirect_url } : { status: a.status };
    },
    async unsubscribe(ref, nonce) {
      return { status: (await call('unsubscribe', matches(REF, ref) && matches(NONCE, nonce), { ref, nonce })).status };
    },
    async acceptDocument(ref) {
      const a = await call('accept-document', matches(REF, ref), { ref });
      return a.status === 'ok' ? { title: a.title, version: a.version } : null;
    },
    // kid may be missing (the conformance suite sends none): it then travels as null, so the shape on the wire is always the same.
    async accept(ref, nonce, { at, docVersion, locale, kid = null }) {
      const valid = matches(REF, ref) && matches(NONCE, nonce) && matches(AT, at) && isRevision(docVersion) && ['ar', 'en'].includes(locale) && (kid === null || matches(KID, kid));
      return { status: (await call('accept', valid, { ref, nonce, at, doc_version: docVersion, locale, link_kid: kid })).status };
    },
    async storefront(slug) {
      const a = await call('storefront', matches(SLUG, slug), { slug });
      return a.status === 'ok' ? { slug: a.slug } : null;
    },
  };
}

/** Throws unless the environment that the key id names (`prod-1`, `staging-3`) fits the deploy: a name that starts with `prod` only on a
 * production deploy, every other name only on a preview. A deploy that does not say which of the two it is gets no key at all. */
function checkDeploy(keyId, deploy) {
  if (deploy !== 'production' && deploy !== 'preview') throw Object.assign(fault('unknown deploy'), { setting: 'VERCEL_ENV' });
  const environment = /^([a-z0-9]{1,12})-[1-9][0-9]*$/.exec(keyId)?.[1];
  if (!environment || environment.startsWith('prod') !== (deploy === 'production')) throw Object.assign(fault('key of another environment'), { setting: 'PUBLIC_GATEWAY_KEY_ID' });
}

/** PUBLIC_GATEWAY_URL, PUBLIC_GATEWAY_KEY_ID, PUBLIC_GATEWAY_SECRET. None set: null (every route answers 503). Partly set, invalid, an
 * address that is a bare IP or localhost, a secret that is also a link key or a rate-limit secret, or link keys that cannot be read
 * (so reuse cannot be ruled out): null plus one error event with no values in it. A key that does not fit the deploy (checkDeploy): the
 * same, and the event names the setting. A deploy that names the preview adapter never gets this port either, so a refused opt-in
 * stays a 503. */
export function gatewayPortFromEnv(env, logger, linkKeys) {
  const raw = [env.PUBLIC_GATEWAY_URL, env.PUBLIC_GATEWAY_KEY_ID, env.PUBLIC_GATEWAY_SECRET];
  if (env.PUBLIC_PREVIEW_ADAPTER !== undefined || raw.every((v) => !v)) return null;
  const [url, keyId, secret] = raw.map((v) => v?.trim());
  try {
    if (!raw.every((v) => v?.trim())) throw fault('partly set');
    checkDeploy(keyId, env.VERCEL_ENV);
    const links = linkSecrets(linkKeys);
    if (links.length === 0) throw fault('link keys unreadable');
    if (/^\[|(^|\.)(localhost|\d+)\.?$/.test(new URL(url).hostname)) throw fault('url must name a host');
    if ([...links, env.PUBLIC_RATE_LIMIT_KEY_SECRET?.trim(), env.PUBLIC_RATE_LIMIT_STORE_TOKEN?.trim()].includes(secret)) throw fault('secret reused');
    return createGatewayPort({ url, keyId, secret, logger });
  } catch (e) {
    try { logger.error(`public_pages_gateway_port_misconfigured${e.setting ? ` setting=${e.setting}` : ''}`); } catch { /* logging never stops the cold start */ }
    return null;
  }
}
