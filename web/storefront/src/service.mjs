// Storefront service (WEB-046, ADR-0076 items 21 and 24): catalogue, cart, stock hold and
// hosted-checkout handoff. It owns carts and orders only (record-ownership S6). It never computes
// an order total, tax or invoice figure, never marks anything paid and never talks to the engine:
// everything outside goes through three injected ports.
//   stock.call(request)      business-operations envelope: reserve_stock, get_outcome
//   figures.forOrder(query)  the amount due, computed by the books side: { minor, currency }
//   payments.createCheckout(tenantId, checkoutRequest) -> { checkout_id, hosted_url, expires_at }
// The tenant always comes from the store's own configuration, never from the caller.
import { randomBytes, randomUUID } from 'node:crypto';
import { URL } from 'node:url';

const HOLD_MS = 30 * 60 * 1000;
const MARGIN_S = 60; // the payment session must end before the stock hold does
const MAX_LINES = 50;
const MAX_QUANTITY = 999;
// Anonymous shoppers must not hold all stock or fill memory. A store may set its own limits
// (maxUnitsPerCart, maxOpenHolds, maxCarts); these apply when it does not.
const CART_MS = 2 * 60 * 60 * 1000;
const LIMITS = { maxUnitsPerCart: 20, maxOpenHolds: 20, maxCarts: 1000 };
// Error codes that prove nothing was reserved. Anything else leaves the order pending.
const NOTHING_RESERVED = new Set(['invalid_request', 'unsupported_contract_version', 'tenant_not_served', 'permission_denied', 'insufficient_stock']);

const refuse = (code) => ({ ok: false, code });
const ulid = () => '0' + [...randomBytes(25)].map((b) => '0123456789ABCDEFGHJKMNPQRSTVWXYZ'[b % 32]).join('');

export function createStorefront({ stores, stock, figures, payments, now = Date.now }) {
  // One map per store, so a cart id means nothing in another store whatever the slugs look like.
  const carts = new Map(Object.keys(stores).map((slug) => [slug, new Map()]));

  const storeFor = (slug) => (typeof slug === 'string' && Object.hasOwn(stores, slug) ? stores[slug] : null);

  const limit = (store, name) => store[name] ?? LIMITS[name];
  // The books side's end time once it has answered, and never later than the one we asked for.
  const holdEnd = (order) => Date.parse(order.expiresAt ?? order.input.expiresAt);
  const holdLive = (order) => Boolean(order) && now() < holdEnd(order);
  // A live hold keeps its cart; so does a checkout, for good: it may be paid (see lapsed).
  const stale = (cart) => now() - cart.createdAt >= CART_MS && !cart.order?.checkout && !holdLive(cart.order);

  function find(slug, cartId) {
    const store = storeFor(slug);
    if (!store) return { error: refuse('store_not_found') };
    const cart = carts.get(slug).get(cartId);
    return cart && !stale(cart) ? { store, cart } : { error: refuse('cart_not_found') };
  }

  function catalogue(slug, locale) {
    const store = storeFor(slug);
    if (!store) return refuse('store_not_found');
    const lang = locale === 'en' ? 'en' : 'ar';
    const items = Object.entries(store.items).map(([itemRef, item]) => ({
      itemRef, name: item.name[lang], unit: item.unit,
      unitPrice: { minor: item.unitPriceMinor, currency: store.currency }, // published copy, display only
    }));
    return { ok: true, items };
  }

  function createCart(slug) {
    const store = storeFor(slug);
    if (!store) return refuse('store_not_found');
    const mine = carts.get(slug);
    for (const [id, cart] of mine) if (stale(cart)) mine.delete(id);
    if (mine.size >= limit(store, 'maxCarts')) return refuse('store_busy');
    const cartId = randomUUID(); // unguessable: whoever holds it is the shopper
    mine.set(cartId, { lines: new Map(), order: null, createdAt: now() });
    return { ok: true, cartId };
  }

  // A cart never reaches the books side: no hold until a real order is placed (record-ownership E4a).
  function setLine(slug, cartId, itemRef, quantity) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    if (cart.order) return refuse('cart_locked');
    if (typeof itemRef !== 'string' || !Object.hasOwn(store.items, itemRef)) return refuse('item_not_found');
    if (!Number.isInteger(quantity) || quantity < 0 || quantity > MAX_QUANTITY) return refuse('invalid_quantity');
    const others = [...cart.lines].reduce((sum, [ref, qty]) => (ref === itemRef ? sum : sum + qty), 0);
    if (quantity === 0) cart.lines.delete(itemRef);
    else if (!cart.lines.has(itemRef) && cart.lines.size >= MAX_LINES) return refuse('cart_full');
    else if (others + quantity > limit(store, 'maxUnitsPerCart')) return refuse('cart_limit');
    else cart.lines.set(itemRef, quantity);
    return { ok: true, lines: [...cart.lines].map(([ref, qty]) => ({ itemRef: ref, quantity: qty })) };
  }

  const envelope = (store, operation, input) => ({
    context: {
      contractVersion: '0.4.0', requestId: ulid(), correlationId: randomUUID(), tenantId: store.tenantId,
      caller: { service: 'storefront', onBehalfOf: { kind: 'system', id: 'storefront' } }, deadlineMs: 10000,
    },
    operation,
    input,
  });

  async function ask(store, operation, input) {
    try {
      return await stock.call(envelope(store, operation, input));
    } catch {
      return null; // transport failure: the outcome is unknown, not a refusal
    }
  }

  // Business-operations section 7: look the key up before sending it again; never use a new key.
  async function reserve(store, cart, order) {
    const { input } = order;
    const lookup = () => ask(store, 'get_outcome', { idempotencyKey: input.idempotencyKey, operation: 'reserve_stock' });
    let response;
    let reserveReply = null; // only a reply to reserve_stock itself can refuse the order, never a failed lookup
    const send = async () => (reserveReply = await ask(store, 'reserve_stock', input));
    if (order.sent) {
      response = await lookup();
      const status = response?.ok ? response.result.status : null;
      if (status === 'not_found' || status === 'not_applied') response = await send();
    } else {
      order.sent = true;
      response = await send();
      if (!response) response = await lookup();
      // A lookup that finds nothing right after a lost call is left pending for the next attempt.
    }
    const result = response?.ok ? response.result : null;
    const ends = Date.parse(result?.expiresAt);
    if (result?.status === 'completed' && result.operation === 'reserve_stock' && result.idempotencyKey === input.idempotencyKey
      && typeof result.reservationId === 'string' && result.reservationId && Number.isFinite(ends)) {
      order.reservationId = result.reservationId;
      order.expiresAt = new Date(Math.min(ends, Date.parse(input.expiresAt))).toISOString();
      return lapsed(cart) ?? { ok: true, orderId: order.id, holdExpiresAt: order.expiresAt };
    }
    if (reserveReply?.ok === false && NOTHING_RESERVED.has(reserveReply.error?.code)) {
      cart.order = null;
      return refuse(reserveReply.error.code === 'insufficient_stock' ? 'out_of_stock' : 'order_failed');
    }
    return refuse('order_pending');
  }

  // An expired hold was released by the books side, so the shopper may start a fresh order. Not once
  // a checkout was requested (even if its reply was lost): it may be paid, and only the payments
  // service knows. That cart stays locked, so the shopper is never sent to pay a second time.
  function lapsed(cart) {
    if (!cart.order || holdLive(cart.order)) return null;
    if (cart.order.checkout) return refuse('payment_unknown');
    cart.order = null;
    return refuse('hold_expired');
  }

  async function placeOrder(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    const ended = lapsed(cart);
    if (ended) return ended;
    if (!cart.order) {
      if (cart.lines.size === 0) return refuse('cart_empty');
      const holds = [...carts.get(slug).values()].filter((c) => holdLive(c.order)).length;
      if (holds >= limit(store, 'maxOpenHolds')) return refuse('store_busy');
      const id = randomUUID();
      const lines = [...cart.lines].map(([itemRef, quantity], i) => ({
        lineRef: `L${i + 1}`, itemRef, locationRef: store.locationRef,
        quantity: String(quantity), unit: store.items[itemRef].unit,
      }));
      // Saved before the first await, so a double click shares one key and one hold.
      cart.order = { id, input: { idempotencyKey: randomUUID(), holdRef: id, expiresAt: new Date(now() + HOLD_MS).toISOString(), lines } };
    }
    const order = cart.order;
    if (order.reservationId) return { ok: true, orderId: order.id, holdExpiresAt: order.expiresAt };
    order.reserving ??= reserve(store, cart, order).finally(() => { order.reserving = null; });
    return order.reserving;
  }

  function trustedCheckoutUrl(value, hosts) {
    try {
      const url = new URL(value);
      const safe = url.protocol === 'https:' && !url.port && !url.username && !url.password && hosts.includes(url.hostname);
      return safe ? url.href : null;
    } catch {
      return null;
    }
  }

  // Draft and hand off only. Payment status is the payments service's fact (connector-payments section 3).
  async function startPayment(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    const ended = lapsed(cart);
    if (ended) return ended;
    const order = cart.order;
    if (!order?.reservationId) return refuse('order_not_placed');
    const holdEnds = holdEnd(order);
    try {
      if (!order.checkout) {
        const amount = await figures.forOrder({ tenantId: store.tenantId, orderId: order.id, lines: order.input.lines });
        const seconds = Math.floor((holdEnds - now()) / 1000) - MARGIN_S;
        if (!Number.isSafeInteger(amount?.minor) || amount.minor < 1 || amount.currency !== store.currency || seconds < 300) {
          return refuse('payment_unavailable');
        }
        // Kept and resent unchanged: the same key with other arguments is an idempotency conflict.
        order.checkout ??= {
          kind: 'checkout_request', idempotency_key: randomUUID(), connection_id: store.paymentConnectionId,
          links: [{ entity: 'sales_order', id: order.id }], amount: { minor: amount.minor, currency: amount.currency },
          mode: 'hosted_redirect', return_path: `/pay/return/${order.id}`, expires_in_s: seconds,
        };
      }
      const session = await payments.createCheckout(store.tenantId, order.checkout);
      const redirectUrl = trustedCheckoutUrl(session?.hosted_url, store.paymentHosts);
      if (!redirectUrl || !(Date.parse(session.expires_at) <= holdEnds)) return refuse('payment_unavailable');
      return { ok: true, orderId: order.id, redirectUrl };
    } catch {
      return refuse('payment_unavailable');
    }
  }

  return { catalogue, createCart, setLine, placeOrder, startPayment };
}
