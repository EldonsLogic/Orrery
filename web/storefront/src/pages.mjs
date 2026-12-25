// The store's own pages (WEB-046): what a shopper's browser opens, on top of the HTTP surface (http.mjs).
// A page asks the surface with the browser's own host, origin, cookie and address. So the store, the limits, the origin
// check, the prices and every refusal are decided there; this file only turns a form into a request and an answer into HTML.
// Plain links and forms, no scripts: a change is a POST that answers with a redirect, so reloading repeats nothing.
import { Buffer } from 'node:buffer';
import { ReadableStream } from 'node:stream/web';
import { URL, URLSearchParams } from 'node:url';
import { pickLocale } from '../../public/src/i18n.mjs';
import { createAssets, themeCss } from './brand.mjs';
import { checkoutRoutes } from './checkout.mjs';
import { COOKIE, FINISHED, MAX_BODY, hostTable } from './http.mjs';
import { priced } from './price.mjs';
import { AT_FIELD, cartView, catalogueView, errorView, nameOf, productPath, productView, to } from './views.mjs';

const HEADERS = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'no-store',
  'content-security-policy': "default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
  'cross-origin-resource-policy': 'same-origin',
  'referrer-policy': 'same-origin', // with no-referrer a browser sends its own forms with `Origin: null`
  'x-content-type-options': 'nosniff',
  'x-robots-tag': 'noindex, nofollow',
};
// The refusals that keep the person on the product page; the others get a page of their own.
const ON_LINE = [...AT_FIELD, 'item_off_sale'];
const ON_PRODUCT = [...ON_LINE, 'cart_full', 'cart_locked'];

const withNumber = ({ quantity, ...typed }) => ({ ...typed, ...(quantity !== undefined && { quantity: numberIn(quantity) }) });

/** Digits of any keyboard in use here become a number; anything else stays as typed, and the surface refuses it. */
function numberIn(text) {
  const plain = text.trim().replace(/[\u0660-\u0669\u06F0-\u06F9]/g, (digit) => digit.codePointAt(0) % 16);
  return /^\d{1,9}$/.test(plain) ? Number(plain) : text;
}

/**
 * A browser's form as the JSON body the surface takes. It is read only when the surface reads it, so inside the
 * surface's limits and its time. What is not a small form becomes a body the surface refuses. `typed` holds the
 * fields as the person sent them, once read; `shape` makes the body's fields of them.
 */
function formOf(request, shape = (typed) => typed) {
  const form = { typed: {} };
  const read = async () => {
    const chunks = [];
    let size = 0;
    for await (const chunk of request.body ?? []) {
      size += chunk.length;
      if (size > MAX_BODY) return 'too large';
      chunks.push(chunk);
    }
    if (!/^application\/x-www-form-urlencoded\s*(;|$)/i.test(request.headers.get('content-type') ?? '')) return 'not a form';
    form.typed = Object.fromEntries(new URLSearchParams(Buffer.concat(chunks).toString('utf8')));
    return JSON.stringify(shape(form.typed));
  };
  form.body = new ReadableStream({
    async pull(controller) {
      controller.enqueue(Buffer.from(await read()));
      controller.close();
    },
  }, { highWaterMark: 0 });
  return form;
}

/**
 * `handle` is what createHandler made for the same `stores`; the result takes the same arguments and passes /v1 on.
 * log(entry) gets what the surface cannot see: a refusal or a failure of the pages themselves, a price they cannot
 * read, a store whose colours they do not take. Never an address, a cookie or anything the shopper wrote.
 */
export function createPages({ handle, stores, now = Date.now, log = () => {} }) {
  const hosts = hostTable(stores);
  const assets = createAssets(stores);
  const note = (store, entry) => {
    try {
      log({ event: 'storefront_page', store, ...entry });
    } catch {
      // writing the log never changes an answer
    }
  };
  for (const [slug, { branding }] of Object.entries(stores)) {
    if ((branding?.light || branding?.dark) && !themeCss(slug, branding)) note(slug, { code: 'colours_refused' });
  }

  return async function pages(request, visitor) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/v1/')) return handle(request, visitor);
    const reading = request.method === 'GET' || request.method === 'HEAD';
    const reply = (status, body, headers) => new Response(request.method === 'HEAD' ? null : body, { status, headers: { ...HEADERS, ...headers } });
    const slug = hosts.get(url.hostname); // for the name and colours on the page; the surface decides for itself
    const file = reading && assets(url.pathname, slug);
    if (file) return reply(200, file.body, { 'content-type': file.type, 'cache-control': 'public, max-age=3600' });

    const lang = pickLocale(url.searchParams.get('lang'));
    // One slash in front: `//elsewhere` as a link would leave the store.
    const page = { lang, self: url.pathname.replace(/^\/+/, '/'), count: 0, store: slug && { slug, name: nameOf(lang, stores[slug].branding) } };
    const html = (status, body, headers) => reply(status, body, { 'content-language': lang, ...headers });
    const refused = ({ code, status, retryAfter }) => html(status, errorView(page, { code, status }), retryAfter ? { 'retry-after': retryAfter } : {});
    // A refusal of the pages themselves; the surface logs its own.
    const refuse = (status, code, headers = {}, more = {}) => {
      note(slug, { status, code, ...more });
      return html(status, errorView(page, { code, status }), headers);
    };

    async function ask(method, path, form, query = {}) {
      const headers = { 'content-type': 'application/json' };
      for (const name of ['cookie', 'origin']) if (request.headers.has(name)) headers[name] = request.headers.get(name);
      const response = await handle(new Request(`${url.origin}${path}?${new URLSearchParams({ lang, ...query })}`, { method, headers, body: form?.body, duplex: 'half' }), visitor);
      return { ...(await response.json()), status: response.status, retryAfter: response.headers.get('retry-after'), cookie: response.headers.get('set-cookie') };
    }

    // What every page shows: the items, and the cart when the browser has one. An unreadable cart is a refusal, not
    // an empty cart: a form sets the number of units, so a wrong number on the page would change the cart.
    async function load() {
      const list = await ask('GET', '/v1/catalogue');
      if (!list.ok) return list;
      const unread = list.items.filter((item) => !priced(item)).map(({ itemRef }) => itemRef);
      if (unread.length) note(slug, { code: 'price_unreadable', count: unread.length, items: unread.slice(0, 5) });
      const cart = request.headers.get('cookie')?.includes(`${COOKIE}=`) ? await ask('GET', '/v1/cart') : null;
      if (cart && !cart.ok && cart.code !== 'cart_not_found') return cart;
      const lines = cart?.ok && !FINISHED.includes(cart.state) ? cart.lines : [];
      page.count = lines.reduce((sum, line) => sum + line.quantity, 0);
      return { ok: true, items: list.items, cart, inCart: (itemRef) => lines.find((line) => line.itemRef === itemRef)?.quantity ?? 0 };
    }

    async function catalogue() {
      const shown = await load();
      return shown.ok ? html(200, catalogueView(page, shown.items)) : refused(shown);
    }

    async function product(itemRef, refusal) {
      const shown = await load();
      if (!shown.ok) return refused(shown);
      const item = shown.items.find((i) => i.itemRef === itemRef);
      if (!item) return refuse(404, 'item_not_found');
      page.self = productPath(itemRef);
      return html(refusal?.status ?? 200, productView(page, item, shown.inCart(itemRef), refusal));
    }

    async function cart(refusal) {
      page.self = '/cart';
      const shown = await load();
      if (!shown.ok) return refused(shown);
      if (shown.cart && !shown.cart.ok) return refused(shown.cart);
      return html(refusal?.status ?? 200, cartView(page, shown.items, shown.cart, refusal));
    }

    const go = (path, headers) => reply(303, null, { location: to(page, path), ...headers });

    async function change(method, path, again, stay) {
      const form = formOf(request, withNumber);
      const result = await ask(method, path, form);
      if (result.ok) return go('/cart', result.cookie && { 'set-cookie': result.cookie });
      return stay.includes(result.code) ? again({ ...result, typed: form.typed }) : refused(result);
    }
    const add = () => change('POST', '/v1/cart', (refusal) => product(refusal.typed.itemRef, refusal), ON_PRODUCT);
    const line = () => {
      page.self = '/cart';
      return change('PUT', '/v1/cart/lines', cart, ON_LINE);
    };

    function routes() {
      if (url.pathname === '/') return { GET: catalogue };
      if (url.pathname === '/cart') return { GET: () => cart(), POST: add };
      if (url.pathname === '/cart/line') return { GET: () => cart(), POST: line };
      const step = /^\/checkout(?:\/([a-z]+))?$/.exec(url.pathname);
      if (step) return checkoutRoutes({ page, now, ask, load, html, refused, refuse, go, form: (shape) => formOf(request, shape) })(step[1]);
      const [, itemRef] = /^\/product\/([^/]+)$/.exec(url.pathname) ?? [];
      return itemRef ? { GET: () => product(decodeURIComponent(itemRef)) } : null;
    }

    try {
      const route = routes();
      if (!route) return refuse(404, 'page_not_found');
      const run = reading ? route.GET : request.method === 'POST' && route.POST;
      if (run) return await run();
      return refuse(405, 'method_not_allowed', { allow: route.POST ? 'GET, HEAD, POST' : 'GET, HEAD' });
    } catch (error) {
      if (error instanceof URIError) return refuse(404, 'page_not_found');
      return refuse(503, 'unavailable', { 'retry-after': '60' }, { error: error?.name }); // its message may hold what the shopper wrote
    }
  };
}
