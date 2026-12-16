// Storefront service (WEB-046, ADR-0076 items 21 and 24): catalogue, cart, delivery choice, stock
// hold, hosted-checkout handoff and cash on delivery. It owns carts and orders only (record-ownership S6). It never computes
// an order total, tax or invoice figure, never marks anything paid and never talks to the engine:
// everything outside goes through three injected ports.
//   stock.call(request)      business-operations envelope: reserve_stock, get_outcome
//   figures.forOrder(query)  the amount due, computed by the books side: { minor, currency }
//   payments.createCheckout(tenantId, checkoutRequest) -> { checkout_id, hosted_url, expires_at }
//   shipping.capabilities(tenantId): the tenant's courier connections (shipping contract `capability`)
// The storefront never creates a shipment: the contract needs a human for that (section 3).
// The tenant always comes from the store's own configuration, never from the caller.
import { randomBytes, randomUUID } from 'node:crypto';
import { URL } from 'node:url';

const HOLD_MS = 30 * 60 * 1000;
const MARGIN_S = 60; // the payment session must end before the stock hold does
// No operation extends a hold yet, so a cash order needs some of it left to be handled.
const COD_MIN_HOLD_MS = 10 * 60 * 1000;
const MAX_LINES = 50;
const MAX_QUANTITY = 999;
// Anonymous shoppers must not hold all stock or fill memory. A store may set its own limits
// (maxUnitsPerCart, maxOpenHolds, maxCarts); these apply when it does not.
const CART_MS = 2 * 60 * 60 * 1000;
const LIMITS = { maxUnitsPerCart: 20, maxOpenHolds: 20, maxCarts: 1000, maxCodOrders: 20 };
// Shipping contract 0.2.0: Egypt and EGP only (SHP-011).
const SHIPPING = { country: 'EG', currency: 'EGP', couriers: new Set(['shipping.bosta', 'shipping.aramex']) };
const CONNECTION_REF = /^[a-z]{2,4}_[A-Za-z0-9_-]{1,64}$/;
// Error codes that prove nothing was reserved. Anything else leaves the order pending.
const NOTHING_RESERVED = new Set(['invalid_request', 'unsupported_contract_version', 'tenant_not_served', 'permission_denied', 'insufficient_stock']);

const refuse = (code) => ({ ok: false, code });
const copy = (confirmed) => ({ ...confirmed, amountDue: { ...confirmed.amountDue } });
const ulid = () => '0' + [...randomBytes(25)].map((b) => '0123456789ABCDEFGHJKMNPQRSTVWXYZ'[b % 32]).join('');

export function createStorefront({ stores, stock, figures, payments, shipping, now = Date.now }) {
  // One map per store, so a cart id means nothing in another store whatever the slugs look like.
  const carts = new Map(Object.keys(stores).map((slug) => [slug, new Map()]));

  const storeFor = (slug) => (typeof slug === 'string' && Object.hasOwn(stores, slug) ? stores[slug] : null);

  const limit = (store, name) => store[name] ?? LIMITS[name];
  // A store that ships needs a delivery choice, so it is priced in. `deliveryOptional`: collection too.
  const needsDelivery = (store) => store.currency === SHIPPING.currency && store.deliveryOptional !== true;
  // The books side's end time once it has answered, and never later than the one we asked for.
  const holdEnd = (order) => Date.parse(order.expiresAt ?? order.input.expiresAt);
  const holdLive = (order) => Boolean(order) && now() < holdEnd(order);
  // A live hold keeps its cart; so do a checkout and a confirmed cash order, for good (see lapsed).
  const stale = (cart) => now() - cart.createdAt >= CART_MS
    && !cart.order?.checkout && !cart.order?.cod && !holdLive(cart.order);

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
    mine.set(cartId, { lines: new Map(), delivery: null, order: null, createdAt: now() });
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

  // Fail closed: a connection is offered only if it is this tenant's and the contract allows it.
  const usable = (store) => (c) => c?.kind === 'capability' && c.tenantId === store.tenantId
    && c.country === SHIPPING.country && SHIPPING.couriers.has(c.connectorId)
    && typeof c.connectionRef === 'string' && CONNECTION_REF.test(c.connectionRef)
    && ((c.environment === 'sandbox' && store.allowSandboxCouriers === true)
      || (c.environment === 'live' && c.sandboxVerified === true))
    && typeof c.codSupported === 'boolean';

  // Cash on delivery is off until the store sets the most it will collect.
  const codAllowed = (store) => Number.isSafeInteger(store.codMaxMinor) && store.codMaxMinor > 0;

  async function couriers(store, country) {
    if (store.currency !== SHIPPING.currency) return { error: refuse('delivery_not_offered') };
    if (country !== SHIPPING.country) return { error: refuse('region_unsupported') };
    try {
      const options = (await shipping.capabilities(store.tenantId)).filter(usable(store))
        .map((c) => ({ connectionRef: c.connectionRef, courier: c.connectorId, cashOnDelivery: c.codSupported && codAllowed(store) }));
      return options.length ? { options } : { error: refuse('shipping_unavailable') };
    } catch {
      return { error: refuse('shipping_unavailable') };
    }
  }

  async function deliveryOptions(slug, country) {
    const store = storeFor(slug);
    if (!store) return refuse('store_not_found');
    const { options, error } = await couriers(store, country);
    return error ?? { ok: true, options };
  }

  async function offeredChoice(store, { country, connectionRef }) {
    const { options, error } = await couriers(store, country);
    if (error) return { error };
    const option = options.find((o) => o.connectionRef === connectionRef);
    return option ? { option } : { error: refuse('delivery_unavailable') };
  }

  // Chosen before the order is placed, so the books side can price it into the amount due.
  async function chooseDelivery(slug, cartId, choice) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    if (cart.order) return refuse('cart_locked');
    const { option, error: refused } = await offeredChoice(store, { ...choice });
    if (refused) return refused;
    if (cart.order) return refuse('cart_locked'); // placed while we were asking
    cart.delivery = { country: choice.country, connectionRef: option.connectionRef };
    return { ok: true, delivery: option };
  }

  // The amount due is the books side's figure; null means we cannot trust what came back.
  async function amountDue(store, cart, order, paymentMethod) {
    const amount = await figures.forOrder({
      tenantId: store.tenantId, orderId: order.id, lines: order.input.lines, paymentMethod,
      delivery: cart.delivery && { connectionRef: cart.delivery.connectionRef },
    });
    const sound = Number.isSafeInteger(amount?.minor) && amount.minor >= 1 && amount.currency === store.currency;
    return sound ? { minor: amount.minor, currency: amount.currency } : null;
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
  // A confirmed cash order is final here too, so it is never placed or delivered twice.
  function lapsed(cart) {
    if (cart.order?.cod) return refuse('cod_confirmed');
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
      if (!cart.delivery && needsDelivery(store)) return refuse('delivery_not_chosen');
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
        const stillOffered = cart.delivery ? await offeredChoice(store, cart.delivery) : null;
        if (stillOffered?.error) return stillOffered.error;
        const amount = await amountDue(store, cart, order, 'online');
        if (order.cod) return refuse('cod_confirmed'); // confirmed for cash while we were asking
        const seconds = Math.floor((holdEnds - now()) / 1000) - MARGIN_S;
        if (!amount || seconds < 300) return refuse('payment_unavailable');
        // Kept and resent unchanged: the same key with other arguments is an idempotency conflict.
        order.checkout ??= {
          kind: 'checkout_request', idempotency_key: randomUUID(), connection_id: store.paymentConnectionId,
          links: [{ entity: 'sales_order', id: order.id }], amount,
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

  async function collect(slug, store, cart, order) {
    const { option, error } = await offeredChoice(store, cart.delivery);
    if (error) return error;
    if (!option.cashOnDelivery) return refuse('cod_unavailable');
    let amount = null;
    try {
      amount = await amountDue(store, cart, order, 'cod');
    } catch {
      // treated like an unusable figure
    }
    // Everything below is checked and written without an await, so nothing can slip in between.
    if (cart.order !== order || !holdLive(order)) return lapsed(cart) ?? refuse('hold_expired');
    if (order.checkout) return refuse('payment_started');
    if (holdEnd(order) - now() < COD_MIN_HOLD_MS) return refuse('hold_ending');
    if (!amount) return refuse('total_unavailable');
    if (amount.minor > store.codMaxMinor) return refuse('cod_limit');
    const confirmed = [...carts.get(slug).values()].filter((c) => c.order?.cod).length;
    if (confirmed >= limit(store, 'maxCodOrders')) return refuse('store_busy');
    order.cod = { ok: true, orderId: order.id, amountDue: amount, holdExpiresAt: order.expiresAt };
    return copy(order.cod);
  }

  // The shopper pays the courier. Nothing is marked paid, and no shipment is created here.
  async function confirmCashOnDelivery(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    if (cart.order?.cod) return copy(cart.order.cod);
    const ended = lapsed(cart);
    if (ended) return ended;
    const order = cart.order;
    if (!order?.reservationId) return refuse('order_not_placed');
    if (order.checkout) return refuse('payment_started');
    if (!cart.delivery) return refuse('delivery_required');
    order.confirming ??= collect(slug, store, cart, order).finally(() => { order.confirming = null; });
    return order.confirming;
  }

  return { catalogue, createCart, setLine, deliveryOptions, chooseDelivery, placeOrder, startPayment, confirmCashOnDelivery };
}
