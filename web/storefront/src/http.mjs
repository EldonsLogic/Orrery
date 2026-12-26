// HTTP surface of the storefront (WEB-046): Web-standard Request in, JSON Response out, no framework.
// - The store, and with it the tenant, comes from the host name through the `hosts` of our own store
//   table. No parameter, header or body field can name a store or a tenant.
// - The cart cookie is the shopper's only proof. No route takes a cart id, and an order id is only compared with
//   the cart's own: it opens nothing.
// - A body may hold only the fields its route names: a price, a total or a tenant in it is refused.
// - Anything that is not exactly `mode: 'local'` is production: no made-up port and no missing bot check.
import { Buffer } from 'node:buffer';
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';
import { LIMITS, createLimits, visitorKeys } from './limits.mjs';
import { codAllowed, createStorefront, within } from './service.mjs';

export const texts = Object.fromEntries(['ar', 'en'].map((lang) => [lang, JSON.parse(readFileSync(new URL(`../messages/${lang}.json`, import.meta.url), 'utf8'))]));
export const COOKIE = '__Host-cart';
const HOSTNAME = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$/;
export const MAX_BODY = 4096;
/** An order in one of these states is over for this browser: its next item starts a new cart. */
export const FINISHED = ['cash_confirmed', 'payment_unknown'];
const HEADERS = {
  'content-type': 'application/json; charset=utf-8',
  'cache-control': 'no-store',
  'content-security-policy': "default-src 'none'; frame-ancestors 'none'",
  'cross-origin-resource-policy': 'same-origin',
  'referrer-policy': 'no-referrer',
  'x-content-type-options': 'nosniff',
  'x-robots-tag': 'noindex, nofollow',
};
// Every code that is not listed here is a 409: the request was understood, the cart or order does not allow it.
const STATUS = {
  invalid_request: 400, invalid_quantity: 400, region_unsupported: 400,
  origin_refused: 403, check_needed: 403,
  store_not_found: 404, cart_not_found: 404, item_not_found: 404, page_not_found: 404, method_not_allowed: 405,
  too_many_requests: 429, visitor_limit: 429,
  store_busy: 503, unavailable: 503, check_unavailable: 503, order_pending: 503, cancel_pending: 503,
  payment_unavailable: 503, shipping_unavailable: 503, total_unavailable: 503,
};

const refuse = (code) => ({ ok: false, code });

function answer(lang, result, headers = {}) {
  const status = result.ok ? 200 : STATUS[result.code] ?? 409;
  const body = result.ok ? result : { ...result, message: texts[lang][result.code] };
  const retry = status === 503 || status === 429 ? { 'retry-after': '60' } : {};
  return new Response(JSON.stringify(body), { status, headers: { ...HEADERS, 'content-language': lang, ...retry, ...headers } });
}
/** For a transport that cannot even build a Request (a broken Host header or address). */
export const badRequest = () => answer('ar', refuse('invalid_request'));

/** Whether a store's orders can be finished in cash: only an Egyptian store's couriers collect, and it needs an issuer and a limit. */
export const takesCash = (store) => store.currency === 'EGP' && Boolean(store.eReceiptIssuer) && codAllowed(store);

/** Host name -> store. The only place that says which store an address belongs to. */
export function hostTable(stores) {
  const hosts = new Map();
  for (const [slug, store] of Object.entries(stores)) {
    for (const host of store.hosts ?? []) {
      if (!HOSTNAME.test(host) || hosts.has(host)) throw new Error('each store host must be a plain host name of one store only');
      hosts.set(host, slug);
    }
  }
  return hosts;
}

function cartOf(request) {
  const found = (request.headers.get('cookie') ?? '').split(';').map((c) => c.trim()).filter((c) => c.startsWith(`${COOKIE}=`));
  return found.length === 1 ? found[0].slice(COOKIE.length + 1) : null; // two carts: we do not pick one
}

/** The body's fields, or null when it is not a small JSON object that holds only `allowed` fields. */
async function fieldsOf(request, allowed) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request.body ?? []) {
    size += chunk.length;
    if (size > MAX_BODY) return null;
    chunks.push(chunk);
  }
  if (size === 0) return {};
  if (!/^application\/json\s*(;|$)/i.test(request.headers.get('content-type') ?? '')) return null;
  try {
    const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const plain = body !== null && typeof body === 'object' && !Array.isArray(body);
    return plain && Object.keys(body).every((key) => allowed.includes(key)) ? body : null;
  } catch {
    return null;
  }
}

/**
 * ports: { stock, figures, payments, shipping } as in service.mjs.
 * botCheck.verify({ store, action, token }) -> { human: true } | anything else. The adapter also checks that
 *   the token was made for this store and action, and that it is used once.
 * log(entry) gets one entry per answered request: store, route, status, code and order id, and on the catalogue the
 *   items left out because they have no name. Never the cart id,
 *   which is a key, and never the visitor's address.
 */
export function createHandler({ stores, ports, botCheck, mode, limits = LIMITS, log = () => {}, now = Date.now, waitMs = 5000, portMs }) {
  const local = mode === 'local';
  const madeUp = [ports.stock, ports.figures, ports.payments, ports.shipping, botCheck].some((port) => port?.synthetic);
  const hosts = hostTable(stores);
  const shop = createStorefront({ stores, now, portMs, ...ports });
  const gate = createLimits(Object.keys(stores).length, limits, now);
  const visitorOf = visitorKeys();

  // Asked before a new order holds stock. Null means: go on.
  async function checkPerson(store, token) {
    if (!botCheck) return local ? null : refuse('check_unavailable');
    if (typeof token !== 'string' || !token) return refuse('check_needed');
    try {
      const verdict = await within(waitMs, botCheck.verify({ store, action: 'place_order', token }));
      return verdict?.human === true ? null : refuse('check_needed');
    } catch {
      return refuse('check_unavailable');
    }
  }

  // Two questions the founders have not answered (README, "Contract gaps"). Until then, outside local mode:
  // no online payment, because the action policy (AP-PAY-01) knows no shopper without a sign-in, and
  // no order in an Egyptian store that names no e-receipt issuer (ADR-0076 item 10).
  const mayPay = local;
  // Nobody is asked yet for the name, phone and address a delivery needs (README, "Not built yet"). So outside local
  // mode no delivery is offered and no cash order is confirmed, whatever a cart holds.
  const mayDeliver = local;
  // An order holds stock, so it starts only where it can be finished: online, or in cash. Both are closed outside local
  // mode, so no order starts there. When cash opens, the service asks the same of the cart (`cashOnly`).
  const mayOrder = (slug) => mayPay || (mayDeliver && takesCash(stores[slug]));

  const deliver = (run) => (asked) => (mayDeliver ? run(asked) : refuse('receiver_closed'));
  // A button of a page may name the order the page was about; another order than the cart's own is left alone.
  const sameOrder = (run) => (asked) => shop.otherOrder(asked.slug, asked.cart, asked.body.orderId) ?? run(asked);

  const named = ({ courier, ...option }, lang) => ({ ...option, courier: texts[lang].couriers[courier] });
  const inWords = (cart, lang) => (cart?.delivery ? { ...cart, delivery: named(cart.delivery, lang) } : cart);
  const viewOf = (slug, cart, lang) => {
    const seen = shop.view(slug, cart);
    return seen.ok ? { ...inWords(seen, lang), earlier: inWords(seen.earlier, lang), ...(!mayDeliver && { noDelivery: 'receiver_closed' }) } : seen;
  };

  // kind: which limit counts the request. fields: all a body may hold. run gets { slug, cart, visitor, lang, query, body }.
  const routes = {
    '/v1/catalogue': { GET: { kind: 'read', run: ({ slug, lang }) => shop.catalogue(slug, lang) } },
    '/v1/delivery-options': {
      GET: {
        kind: 'act',
        run: deliver(async ({ slug, lang, query }) => {
          const result = await shop.deliveryOptions(slug, query.get('country'));
          return result.ok ? { ok: true, options: result.options.map((o) => named(o, lang)) } : result;
        }),
      },
    },
    '/v1/cart': {
      GET: { kind: 'read', run: ({ slug, cart, lang }) => viewOf(slug, cart, lang) },
      POST: {
        kind: 'act',
        fields: ['itemRef', 'quantity'],
        run: ({ slug, cart, visitor, lang, body: { itemRef, quantity } }) => {
          // One cart per browser, until its order is final or waits for the payments service.
          const old = shop.view(slug, cart);
          const keep = old.ok && !FINISHED.includes(old.state);
          const { ok, code, cartId } = keep ? shop.setLine(slug, cart, itemRef, quantity) : shop.createCart(slug, itemRef, quantity, visitor, old.ok ? cart : null);
          // 0 takes a line out. A line that was not there is a mistake to name, not a change that worked.
          if (ok && keep && quantity === 0 && !old.lines.some((line) => line.itemRef === itemRef)) return refuse('invalid_quantity');
          return ok ? { ...viewOf(slug, cartId ?? cart, lang), cartId } : refuse(code);
        },
      },
    },
    '/v1/cart/lines': { PUT: { kind: 'act', fields: ['itemRef', 'quantity'], run: ({ slug, cart, body }) => shop.setLine(slug, cart, body.itemRef, body.quantity) } },
    '/v1/cart/delivery': {
      PUT: {
        kind: 'act',
        fields: ['country', 'connectionRef'],
        run: deliver(async ({ slug, cart, lang, body }) => {
          const result = await shop.chooseDelivery(slug, cart, body);
          return result.ok ? { ok: true, delivery: named(result.delivery, lang) } : result;
        }),
      },
    },
    '/v1/order': {
      POST: {
        kind: 'act',
        fields: ['check', 'orderId'],
        run: sameOrder(({ slug, cart, body }) => (mayOrder(slug) ? shop.placeOrder(slug, cart, () => checkPerson(slug, body.check), { cashOnly: !mayPay }) : refuse('store_closed'))),
      },
      DELETE: { kind: 'act', fields: ['orderId'], run: sameOrder(({ slug, cart }) => shop.cancelOrder(slug, cart)) },
    },
    '/v1/order/payment': { POST: { kind: 'act', run: ({ slug, cart }) => (mayPay ? shop.startPayment(slug, cart) : refuse('payment_closed')) } },
    '/v1/order/cash-quote': { POST: { kind: 'act', fields: ['orderId'], run: deliver(sameOrder(({ slug, cart }) => shop.quoteCash(slug, cart))) } },
    '/v1/order/cash': { POST: { kind: 'act', fields: ['quoteId', 'orderId'], run: deliver(sameOrder(({ slug, cart, body }) => shop.confirmCashOnDelivery(slug, cart, body.quoteId))) } },
  };

  // A browser names the page a change comes from. Without that proof the cart cookie alone is not enough.
  const fromOurPage = (request, url) => request.headers.get('origin') === `${local ? url.protocol : 'https:'}//${url.host}`;

  async function respond(request, url, lang, address, note) {
    const say = (result, headers) => {
      note.code = result.code;
      return answer(lang, result, headers);
    };
    if (madeUp && !local) return say(refuse('unavailable'));
    const slug = hosts.get(url.hostname);
    if (!slug) return say(refuse('store_not_found'));
    note.store = slug;
    const path = routes[url.pathname];
    if (!path) return say(refuse('page_not_found'));
    const route = Object.hasOwn(path, request.method) ? path[request.method] : null;
    if (!route) return say(refuse('method_not_allowed'), { allow: Object.keys(path).join(', ') });
    note.route = `${request.method} ${url.pathname}`;
    if (request.method !== 'GET' && !fromOurPage(request, url)) return say(refuse('origin_refused'));

    const visitor = visitorOf(address);
    const { reached, retryAfter, free } = gate.enter(route.kind, slug, visitor);
    if (reached) return say(refuse(reached === 'visitor' ? 'too_many_requests' : 'store_busy'), { 'retry-after': String(retryAfter) });
    try {
      const body = await within(waitMs, fieldsOf(request, route.fields ?? []));
      if (!body) return say(refuse('invalid_request'));
      const { cartId, unnamed, ...result } = await route.run({ slug, cart: cartOf(request), visitor, lang, query: url.searchParams, body });
      note.orderId = result.orderId ?? result.order?.orderId;
      if (unnamed?.length) note.unnamed = { count: unnamed.length, items: unnamed.slice(0, 5) };
      // No Max-Age: the cookie ends with the browser session.
      return say(result, cartId ? { 'set-cookie': `${COOKIE}=${cartId}; Path=/; Secure; HttpOnly; SameSite=Lax` } : {});
    } finally {
      free();
    }
  }

  /** `address` is the visitor's network address as the transport saw it, never one the visitor names. */
  return async function handle(request, { address } = {}) {
    const url = new URL(request.url);
    const lang = url.searchParams.get('lang') === 'en' ? 'en' : 'ar';
    const note = {};
    let response;
    try {
      response = await respond(request, url, lang, address, note);
    } catch {
      response = answer(lang, refuse('unavailable'));
    }
    try {
      log({ event: 'storefront_request', ...note, status: response.status });
    } catch {
      // writing the log never changes an answer
    }
    return response;
  };
}
