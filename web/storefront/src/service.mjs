// Storefront service (WEB-046, ADR-0076 items 21 and 24): catalogue, cart, delivery choice, stock
// hold, hosted-checkout handoff and cash on delivery. It owns carts and orders only (record-ownership S6). It never computes
// an order total, tax or invoice figure, never marks anything paid and never talks to the engine:
// everything outside goes through four injected ports.
//   stock.call(request)      business-operations envelope: reserve_stock, release_stock, get_outcome
//   figures.forOrder(query)  the amount due, computed by the books side: { minor, currency }
//   payments.createCheckout(tenantId, checkoutRequest) -> { checkout_id, hosted_url, expires_at }
//   shipping.capabilities(tenantId): the tenant's courier connections (shipping contract `capability`)
// The storefront never creates a shipment: the contract needs a human for that (section 3).
// The tenant always comes from the store's own configuration, never from the caller.
import { randomBytes, randomUUID } from 'node:crypto';
import { clearTimeout, setTimeout } from 'node:timers';
import { URL } from 'node:url';
import { priced } from './price.mjs';

const HOLD_MS = 30 * 60 * 1000;
const MARGIN_S = 60; // the payment session must end before the stock hold does
// No operation extends a hold yet, so a cash order needs some of it left to be handled.
const COD_MIN_HOLD_MS = 10 * 60 * 1000;
/** The longest a shopper can have to confirm a cash order. */
export const CONFIRM_MS = HOLD_MS - COD_MIN_HOLD_MS;
const MAX_LINES = 50;
const MAX_QUANTITY = 999;
const PORT_MS = 10000;
const TIMESTAMP = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$/; // the contract's
// These bound what anonymous shoppers can keep in memory and how many holds are open. They count holds, not
// units: one shopper can still hold all of an item with little stock (README, "Not built yet" item 7).
// A store may set its own (whole numbers above zero); these apply when it does not or its value is unusable.
const CART_MS = 2 * 60 * 60 * 1000;
const LIMITS = { maxUnitsPerCart: 20, maxOpenHolds: 20, maxCarts: 1000, maxCodOrders: 20 };
// Shipping contract 0.2.0: Egypt and EGP only (SHP-011).
export const SHIPPING = { country: 'EG', currency: 'EGP', couriers: new Set(['shipping.bosta', 'shipping.aramex']) };
const CONNECTION_REF = /^[a-z]{2,4}_[A-Za-z0-9_-]{1,64}$/;
// Error codes that prove nothing was reserved. Anything else leaves the order pending.
const NOTHING_RESERVED = new Set(['invalid_request', 'unsupported_contract_version', 'tenant_not_served', 'permission_denied', 'insufficient_stock']);
// Answers to a release that prove the stock is no longer held: released before, or expired.
const ALREADY_RELEASED = new Set(['duplicate_effect', 'not_found']);

/** Cash on delivery is off until the store sets the most it will collect. */
export const codAllowed = (store) => Number.isSafeInteger(store.codMaxMinor) && store.codMaxMinor > 0;

/** A text in the language asked for, else in the other one, with the language it is in; null when there is none. */
export function textIn(lang, texts) {
  const own = [lang, lang === 'ar' ? 'en' : 'ar'].find((l) => typeof texts?.[l] === 'string' && texts[l].trim());
  return own ? { text: texts[own], lang: own } : null;
}
// An item without any name is not sold: no page could say what it is.
const listed = (store, itemRef) => typeof itemRef === 'string' && Object.hasOwn(store.items, itemRef) && Boolean(textIn('ar', store.items[itemRef]?.name));

const refuse = (code) => ({ ok: false, code });
const copy = (confirmed) => ({ ...confirmed, amountDue: { ...confirmed.amountDue } });
const ulid = () => '0' + [...randomBytes(25)].map((b) => '0123456789ABCDEFGHJKMNPQRSTVWXYZ'[b % 32]).join('');

// A port that never answers must not keep a visitor, or a store's places, for ever.
export function within(ms, work) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('no answer in time')), ms); });
  return Promise.race([work, late]).finally(() => clearTimeout(timer));
}

export function createStorefront({ stores, stock, figures, payments, shipping, now = Date.now, portMs = PORT_MS }) {
  // One map per store, so a cart id means nothing in another store whatever the slugs look like.
  const carts = new Map(Object.keys(stores).map((slug) => [slug, new Map()]));

  const storeFor = (slug) => (typeof slug === 'string' && Object.hasOwn(stores, slug) ? stores[slug] : null);

  const limit = (store, name) => (Number.isSafeInteger(store[name]) && store[name] > 0 ? store[name] : LIMITS[name]);
  // A store that ships needs a delivery choice, so it is priced in. `deliveryOptional`: collection too.
  const needsDelivery = (store) => store.currency === SHIPPING.currency && store.deliveryOptional !== true;
  // The books side's end time once it has answered, and never later than the one we asked for.
  const holdEnd = (order) => Date.parse(order.expiresAt ?? order.input.expiresAt);
  const holdLive = (order) => Boolean(order) && now() < holdEnd(order);
  // The last moment a cash order can be confirmed: what a page tells the shopper, and what cashTotal refuses by.
  const confirmEnd = (order) => holdEnd(order) - COD_MIN_HOLD_MS;
  // A live hold keeps its cart, and so does an order being placed; a checkout and a confirmed cash order
  // keep it for good (see closed).
  const stale = (cart) => now() - cart.createdAt >= CART_MS
    && !cart.placing && !cart.order?.checkout && !cart.order?.cod && !holdLive(cart.order);

  // `placing` counts requests that wait to place this cart's order; what they place must not change meanwhile.
  const locked = (cart) => Boolean(cart.order || cart.placing);

  function find(slug, cartId) {
    const store = storeFor(slug);
    if (!store) return { error: refuse('store_not_found') };
    const cart = carts.get(slug).get(cartId);
    return cart && !stale(cart) ? { store, cart } : { error: refuse('cart_not_found') };
  }

  // One visitor gets at most a quarter of what a store allows (at least one), so a visitor alone
  // cannot use up a store's carts, stock holds or cash orders.
  function noRoom(slug, store, name, visitor, counts) {
    const taken = [...carts.get(slug).values()].filter(counts);
    const max = limit(store, name);
    const own = taken.filter((c) => c.visitor === visitor).length;
    if (own >= Math.max(1, Math.floor(max / 4))) return refuse('visitor_limit');
    return taken.length >= max ? refuse('store_busy') : null;
  }

  // A full store makes room by dropping one cart: the oldest of the visitor with the most, the new cart
  // counted too. So whoever fills a store loses carts, not the shoppers who have one. A cart with an order,
  // or with one being placed, is never dropped.
  function dropCart(mine, visitor) {
    const open = [...mine].filter(([, cart]) => !locked(cart));
    const counts = new Map([[visitor, 1]]);
    for (const [, cart] of open) counts.set(cart.visitor, (counts.get(cart.visitor) ?? 0) + 1);
    const most = Math.max(...counts.values());
    const oldest = open.find(([, cart]) => counts.get(cart.visitor) === most); // a Map keeps the order of making
    return Boolean(oldest) && mine.delete(oldest[0]);
  }

  // `nameLang` is there only when the name is not in the language asked for.
  const named = (lang, names) => {
    const own = textIn(lang, names);
    return { name: own.text, ...(own.lang !== lang && { nameLang: own.lang }) };
  };

  function catalogue(slug, locale) {
    const store = storeFor(slug);
    if (!store) return refuse('store_not_found');
    const lang = locale === 'en' ? 'en' : 'ar';
    const unnamed = Object.keys(store.items).filter((itemRef) => !listed(store, itemRef)); // for the log
    const items = Object.entries(store.items).filter(([itemRef]) => listed(store, itemRef)).map(([itemRef, item]) => ({
      itemRef, ...named(lang, item.name), unit: item.unit, ...(item.description && { description: item.description[lang] }),
      unitPrice: { minor: item.unitPriceMinor, currency: store.currency }, // published copy, display only
    }));
    return { ok: true, items, unnamed };
  }

  // A cart starts with its first item, so a visit alone takes no place. `visitor` is an opaque key for
  // whoever asks; callers without one share a single visitor's part. `earlier` is the browser's cart before this
  // one, when its order is final, so the shopper can still find that order.
  function createCart(slug, itemRef, quantity, visitor = 'unknown', earlier = null) {
    const store = storeFor(slug);
    if (!store) return refuse('store_not_found');
    const cart = { visitor, lines: new Map(), delivery: null, order: null, placing: 0, createdAt: now(), earlier };
    const first = putLine(store, cart, itemRef, quantity);
    if (!first.ok) return first;
    if (cart.lines.size === 0) return refuse('invalid_quantity');
    const mine = carts.get(slug);
    for (const [id, old] of mine) if (stale(old)) mine.delete(id);
    const full = noRoom(slug, store, 'maxCarts', visitor, () => true);
    if (full && !(full.code === 'store_busy' && dropCart(mine, visitor))) return full;
    const cartId = randomUUID(); // unguessable: whoever holds it is the shopper
    mine.set(cartId, cart);
    return { ok: true, cartId };
  }

  const linesOf = (cart) => [...cart.lines].map(([itemRef, quantity]) => ({ itemRef, quantity }));

  function seen({ lines, delivery, order }) {
    let state = 'open';
    if (order?.cod) state = 'cash_confirmed';
    else if (order && !holdLive(order)) state = order.checkout ? 'payment_unknown' : 'hold_ended';
    else if (order) state = order.release ? 'cancelling' : order.checkout ? 'payment_started' : order.reservationId ? 'held' : 'placing';
    return {
      state, lines: linesOf({ lines }), delivery: delivery && { ...delivery },
      order: order && {
        orderId: order.id, holdExpiresAt: order.expiresAt ?? null, confirmBy: order.expiresAt ? new Date(confirmEnd(order)).toISOString() : null,
        amountDue: order.cod ? { ...order.cod.amountDue } : null,
      },
    };
  }

  // What the shopper may see of a cart, and of the cart before it. Reads only. `noDelivery`: why nothing can be delivered.
  function view(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    const { cart: earlier } = find(slug, cart.earlier);
    return { ok: true, ...seen(cart), noDelivery: noDelivery(store)?.code ?? null, earlier: earlier ? seen(earlier) : null };
  }

  // A cart never reaches the books side: no hold until a real order is placed (record-ownership E4a).
  function setLine(slug, cartId, itemRef, quantity) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    return locked(cart) ? refuse('cart_locked') : putLine(store, cart, itemRef, quantity);
  }

  // An item is sold only at a price that can be read: what a page cannot show is not ordered either.
  const onSale = ({ items, currency }, itemRef) => priced({ unitPrice: { minor: items[itemRef].unitPriceMinor, currency }, unit: items[itemRef].unit });

  function putLine(store, cart, itemRef, quantity) {
    const leaving = quantity === 0 && cart.lines.has(itemRef); // an item the store stopped selling can still be taken out
    if (!leaving && !listed(store, itemRef)) return refuse('item_not_found');
    if (!leaving && !onSale(store, itemRef)) return refuse('item_off_sale');
    if (!Number.isInteger(quantity) || quantity < 0) return refuse('invalid_quantity');
    if (quantity > MAX_QUANTITY) return refuse('cart_limit');
    const others = [...cart.lines].reduce((sum, [ref, qty]) => (ref === itemRef ? sum : sum + qty), 0);
    if (quantity === 0) cart.lines.delete(itemRef);
    else if (!cart.lines.has(itemRef) && cart.lines.size >= MAX_LINES) return refuse('cart_full');
    else if (others + quantity > limit(store, 'maxUnitsPerCart')) return refuse('cart_limit');
    else cart.lines.set(itemRef, quantity);
    return { ok: true, lines: linesOf(cart) };
  }

  // Fail closed: a connection is offered only if it is this tenant's and the contract allows it.
  const usable = (store) => (c) => c?.kind === 'capability' && c.tenantId === store.tenantId
    && c.country === SHIPPING.country && SHIPPING.couriers.has(c.connectorId)
    && typeof c.connectionRef === 'string' && CONNECTION_REF.test(c.connectionRef)
    && ((c.environment === 'sandbox' && store.allowSandboxCouriers === true)
      || (c.environment === 'live' && c.sandboxVerified === true))
    && typeof c.codSupported === 'boolean';

  const noDelivery = (store) => (store.currency === SHIPPING.currency ? null : refuse('delivery_not_offered'));

  async function couriers(store, country) {
    const none = noDelivery(store);
    if (none) return { error: none };
    if (country !== SHIPPING.country) return { error: refuse('region_unsupported') };
    try {
      const options = (await within(portMs, shipping.capabilities(store.tenantId))).filter(usable(store))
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
    if (locked(cart)) return refuse('cart_locked');
    const asked = { ...choice }; // our own copy: the caller's object may change while we ask
    const { option, error: refused } = await offeredChoice(store, asked);
    if (refused) return refused;
    if (locked(cart)) return refuse('cart_locked'); // placed while we were asking
    cart.delivery = { country: asked.country, connectionRef: option.connectionRef, courier: option.courier };
    return { ok: true, delivery: option };
  }

  // The amount due is the books side's figure; null means we cannot trust what came back.
  async function amountDue(store, cart, order, paymentMethod) {
    // A price damaged after the hold: no total is asked for. An item the store stopped selling keeps its order.
    if ([...cart.lines.keys()].some((itemRef) => listed(store, itemRef) && !onSale(store, itemRef))) return null;
    const amount = await within(portMs, figures.forOrder({
      tenantId: store.tenantId, orderId: order.id, lines: order.input.lines, paymentMethod,
      delivery: cart.delivery && { connectionRef: cart.delivery.connectionRef },
    }));
    const sound = Number.isSafeInteger(amount?.minor) && amount.minor >= 1 && amount.currency === store.currency;
    return sound ? { minor: amount.minor, currency: amount.currency } : null;
  }

  const envelope = (store, operation, input) => ({
    context: {
      contractVersion: '0.5.0', requestId: ulid(), correlationId: randomUUID(), tenantId: store.tenantId,
      caller: { service: 'storefront', onBehalfOf: { kind: 'system', id: 'storefront' } }, deadlineMs: PORT_MS,
    },
    operation,
    input,
  });

  async function ask(store, operation, input) {
    try {
      return await within(portMs, stock.call(envelope(store, operation, input)));
    } catch {
      return null; // transport failure: the outcome is unknown, not a refusal
    }
  }

  // Business-operations section 7: look the key up before sending it again; never use a new key.
  // `refusal` comes only from a reply to the write itself, never from a failed lookup.
  async function once(store, operation, job) {
    const { input } = job;
    const lookup = () => ask(store, 'get_outcome', { idempotencyKey: input.idempotencyKey, operation });
    let direct = null;
    const send = async () => (direct = await ask(store, operation, input));
    let response;
    if (job.sent) {
      response = await lookup();
      const status = response?.ok ? response.result?.status : null;
      if (status === 'not_found' || status === 'not_applied') response = await send();
    } else {
      job.sent = true;
      // A lookup that finds nothing right after a lost call is left pending for the next attempt.
      response = (await send()) ?? (await lookup());
    }
    const result = response?.ok ? response.result : null;
    const done = result?.status === 'completed' && result.operation === operation && result.idempotencyKey === input.idempotencyKey;
    return { result: done ? result : null, refusal: direct?.ok === false ? direct.error?.code : null };
  }

  // An order that ends without having been confirmed or paid. The cart is open again and remembers which one it was.
  function drop(cart) {
    cart.dropped = cart.order.id;
    cart.order = null;
  }

  // A page that was open before may be about another order than the cart's own. Its buttons name theirs, which is only
  // compared here, never looked up. Null means: go on.
  function otherOrder(slug, cartId, orderId) {
    const { cart } = find(slug, cartId);
    if (!cart || orderId === undefined || orderId === cart.order?.id) return null;
    return refuse(orderId === cart.dropped ? 'order_closed' : 'order_changed');
  }

  async function reserve(store, cart, order) {
    const { result, refusal } = await once(store, 'reserve_stock', order);
    if (cart.order !== order) return refuse('hold_expired'); // a late reply never touches a newer order
    const ends = typeof result?.expiresAt === 'string' && TIMESTAMP.test(result.expiresAt) ? Date.parse(result.expiresAt) : NaN;
    if (result && typeof result.reservationId === 'string' && result.reservationId && Number.isFinite(ends)) {
      order.reservationId = result.reservationId;
      order.expiresAt = new Date(Math.min(ends, Date.parse(order.input.expiresAt))).toISOString();
      return closed(cart) ?? { ok: true, orderId: order.id, holdExpiresAt: order.expiresAt };
    }
    if (NOTHING_RESERVED.has(refusal)) {
      drop(cart);
      return refuse(refusal === 'insufficient_stock' ? 'out_of_stock' : 'order_failed');
    }
    return refuse('order_pending');
  }

  async function release(store, cart, order) {
    const { result, refusal } = await once(store, 'release_stock', order.release);
    if (!result && !ALREADY_RELEASED.has(refusal)) return refuse('cancel_pending');
    if (cart.order === order) drop(cart);
    return { ok: true };
  }

  // The shopper gives the held stock back and may change the cart again. Not once an online payment
  // was requested (it may be paid) and not after a confirmed cash order.
  async function cancelOrder(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    if (cart.placing) return refuse('order_pending'); // that request could still place an order after a "done"
    const { order } = cart;
    if (order && !order.release) {
      const ended = closed(cart);
      if (ended) return ended.code === 'hold_expired' ? { ok: true } : ended;
      if (order.checkout) return refuse('payment_started');
      if (!order.reservationId) return refuse('order_pending');
      // Set before the first await: from here on the order can be neither paid nor confirmed.
      order.release = { input: { idempotencyKey: randomUUID(), reservationId: order.reservationId, reason: 'cancelled' } };
    }
    if (!order) return { ok: true };
    order.releasing ??= release(store, cart, order).finally(() => { order.releasing = null; });
    return order.releasing;
  }

  // An expired hold was released by the books side, so the shopper may start a fresh order. Not once
  // a checkout was requested (even if its reply was lost): it may be paid, and only the payments
  // service knows. That cart stays locked, so the shopper is never sent to pay a second time.
  // A confirmed cash order is final here too, so it is never placed or delivered twice.
  function closed(cart) {
    if (cart.order?.cod) return refuse('cod_confirmed');
    if (!cart.order) return null;
    if (holdLive(cart.order)) return cart.order.release ? refuse('cancel_pending') : null;
    if (cart.order.checkout) return refuse('payment_unknown');
    drop(cart);
    return refuse('hold_expired');
  }

  // Why this cart cannot become a new order; null when it can. Asked before the person check, which costs a call and
  // the shopper's token, and again when the order is saved. `cashOnly`: there is no other way to finish an order.
  function stops(slug, store, cart, cashOnly) {
    if (cart.lines.size === 0) return refuse('cart_empty');
    const items = [...cart.lines.keys()];
    if (!items.every((itemRef) => listed(store, itemRef))) return refuse('item_not_found');
    if (!items.every((itemRef) => onSale(store, itemRef))) return refuse('item_off_sale');
    if (!cart.delivery && (cashOnly || needsDelivery(store))) return refuse('delivery_not_chosen');
    if (cashOnly && noRoom(slug, store, 'maxCodOrders', cart.visitor, (c) => c.order?.cod)) return refuse('cod_full');
    return noRoom(slug, store, 'maxOpenHolds', cart.visitor, (c) => holdLive(c.order));
  }

  // `check` is asked before a new order only: a repeated request finds the order it already made.
  async function placeOrder(slug, cartId, check = null, { cashOnly = false } = {}) {
    const { store, cart, error } = find(slug, cartId);
    if (error) return error;
    if (cart.order) return place(slug, store, cart, cashOnly);
    const stopped = stops(slug, store, cart, cashOnly);
    if (stopped) return stopped;
    cart.placing += 1; // until the order is saved or refused
    try {
      const refused = check && (await check());
      if (refused) return refused;
      // A courier that is gone is found before stock is held, while another one can still be chosen.
      const { option, error: gone } = cart.delivery ? await offeredChoice(store, cart.delivery) : {};
      if (gone && !cart.order) { // a double click may have placed it meanwhile, or may still do so
        if (gone.code === 'delivery_unavailable' && cart.placing === 1) cart.delivery = null;
        return gone;
      }
      if (cashOnly && !cart.order && option && !option.cashOnDelivery) return refuse('cod_unavailable');
      return place(slug, store, cart, cashOnly);
    } finally {
      cart.placing -= 1;
    }
  }

  // Saves the order before anything is waited for, so what was checked just now still holds.
  function place(slug, store, cart, cashOnly) {
    const ended = closed(cart);
    if (ended) return ended;
    if (!cart.order) {
      const stopped = stops(slug, store, cart, cashOnly);
      if (stopped) return stopped;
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
    const ended = closed(cart);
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
        if (order.release) return refuse('cancel_pending'); // or cancelled
        const seconds = Math.floor((holdEnds - now()) / 1000) - MARGIN_S;
        if (seconds < 300) return refuse('hold_ending');
        if (!amount) return refuse('payment_unavailable');
        // Kept and resent unchanged: the same key with other arguments is an idempotency conflict.
        order.checkout ??= {
          kind: 'checkout_request', idempotency_key: randomUUID(), connection_id: store.paymentConnectionId,
          links: [{ entity: 'sales_order', id: order.id }], amount,
          mode: 'hosted_redirect', return_path: `/pay/return/${order.id}`, expires_in_s: seconds,
        };
      }
      const session = await within(portMs, payments.createCheckout(store.tenantId, order.checkout));
      const redirectUrl = trustedCheckoutUrl(session?.hosted_url, store.paymentHosts);
      if (!redirectUrl || !(Date.parse(session.expires_at) <= holdEnds)) return refuse('payment_unavailable');
      return { ok: true, orderId: order.id, redirectUrl };
    } catch {
      return refuse('payment_unavailable');
    }
  }

  // The cash total, and every reason to refuse one. `use` runs right after the checks, without an
  // await in between, so nothing can slip in.
  async function cashTotal(store, cart, order, use) {
    const { option, error } = await offeredChoice(store, cart.delivery);
    if (error) return error;
    if (!option.cashOnDelivery) return refuse('cod_unavailable');
    let amount = null;
    try {
      amount = await amountDue(store, cart, order, 'cod');
    } catch {
      // treated like an unusable figure
    }
    if (cart.order !== order) return refuse(order.release ? 'order_closed' : 'hold_expired'); // cancelled, or out of time
    const ended = closed(cart);
    if (ended) return ended;
    if (order.checkout) return refuse('payment_started');
    if (now() > confirmEnd(order)) return refuse('hold_ending');
    if (!amount) return refuse('total_unavailable');
    if (amount.minor > store.codMaxMinor) return refuse('cod_limit');
    return use(amount);
  }

  function cashOrder(slug, cartId) {
    const { store, cart, error } = find(slug, cartId);
    const refused = error ?? closed(cart);
    if (refused) return { refused };
    const { order } = cart;
    if (!order?.reservationId) return { refused: refuse('order_not_placed') };
    if (order.checkout) return { refused: refuse('payment_started') };
    return cart.delivery ? { store, cart, order } : { refused: refuse('delivery_required') };
  }

  // The shopper sees the total, delivery included, before confirming. The quote id stands for that
  // total, so no amount ever comes back from the browser.
  async function quoteCash(slug, cartId) {
    const { store, cart, order, refused } = cashOrder(slug, cartId);
    if (refused) return refused;
    return cashTotal(store, cart, order, (amount) => {
      if (order.quote?.minor !== amount.minor) order.quote = { id: randomUUID(), minor: amount.minor };
      return { ok: true, orderId: order.id, quoteId: order.quote.id, amountDue: amount, holdExpiresAt: order.expiresAt };
    });
  }

  // The shopper pays the courier. Nothing is marked paid, and no shipment is created here.
  async function confirmCashOnDelivery(slug, cartId, quoteId) {
    const known = find(slug, cartId).cart?.order?.cod;
    if (known) return copy(known);
    const { store, cart, order, refused } = cashOrder(slug, cartId);
    if (refused) return refused;
    order.confirming ??= cashTotal(store, cart, order, (amount) => {
      if (!order.quote || order.quote.id !== quoteId) return refuse('quote_needed');
      if (order.quote.minor !== amount.minor) return refuse('total_changed');
      // A code of its own: a confirmed order cannot be finished or cancelled here, and waiting does not help.
      if (noRoom(slug, store, 'maxCodOrders', cart.visitor, (c) => c.order?.cod)) return refuse('cod_full');
      order.cod = { ok: true, orderId: order.id, amountDue: amount, holdExpiresAt: order.expiresAt };
      return copy(order.cod);
    }).finally(() => { order.confirming = null; });
    return order.confirming;
  }

  return {
    catalogue, createCart, view, setLine, deliveryOptions, chooseDelivery, otherOrder,
    placeOrder, cancelOrder, startPayment, quoteCash, confirmCashOnDelivery,
  };
}
