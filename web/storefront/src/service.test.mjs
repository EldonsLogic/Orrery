import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { setImmediate as turn } from 'node:timers/promises';
import { URL } from 'node:url';
import { createFakes } from './fakes.mjs';
import { CONFIRM_MS, createStorefront } from './service.mjs';

// Words in http.mjs that look like a refusal code and are none.
const STATES = new Set(['cash_confirmed', 'payment_unknown', 'place_order', 'storefront_request']);
const load = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const fixtures = load('../fixtures/stores.json');
// Most tests use a store that also lets shoppers collect, so an order needs no courier.
const stores = { ...fixtures, 'demo-trading': { ...fixtures['demo-trading'], deliveryOptional: true } };
const SLUG = 'demo-trading';

function setup(overrides = {}) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const fakes = createFakes({ stores, now });
  const shop = createStorefront({ stores, now, ...fakes, ...overrides });
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
  const operations = () => fakes.calls.stock.map((c) => c.operation);
  return { shop, fakes, clock, cartId, operations };
}

test('catalogue is per store, Arabic by default; unknown stores are refused', () => {
  const { shop } = setup();
  assert.equal(shop.catalogue(SLUG).items[0].name, stores[SLUG].items['ITEM-A'].name.ar);
  assert.equal(shop.catalogue('demo-gifts', 'en').items.length, 1);
  for (const slug of ['nope', '__proto__', 'constructor', undefined]) {
    assert.equal(shop.catalogue(slug).code, 'store_not_found');
  }
});

test('a cart never calls out, and refuses bad input', () => {
  const { shop, fakes, cartId } = setup();
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-X', 1).code, 'item_not_found');
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1000).code, 'cart_limit');
  for (const bad of [-1, 1.5, '2', NaN]) assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', bad).code, 'invalid_quantity');
  assert.deepEqual(fakes.calls, { stock: [], figures: [], payments: [], shipping: [] });
});

test('a cart of one store does not exist in another', async () => {
  const { shop, fakes, cartId } = setup();
  assert.equal(shop.setLine('demo-gifts', cartId, 'ITEM-A', 1).code, 'cart_not_found');
  assert.equal((await shop.placeOrder('demo-gifts', cartId)).code, 'cart_not_found');
  assert.equal((await shop.startPayment('demo-gifts', cartId)).code, 'cart_not_found');
  assert.equal(fakes.calls.stock.length, 0);
});

test('two stores of one company do not share carts', () => {
  const two = { ...stores, 'demo-outlet': { ...stores[SLUG], items: {} } };
  const shop = createStorefront({ stores: two, ...createFakes({ stores: two }) });
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 1);
  assert.equal(shop.setLine('demo-outlet', cartId, 'ITEM-A', 1).code, 'cart_not_found');
});

test('a slash in a store slug cannot reach another store\'s cart', () => {
  const two = { a: stores[SLUG], 'a/b': stores[SLUG] };
  const shop = createStorefront({ stores: two, ...createFakes({ stores: two }) });
  const { cartId } = shop.createCart('a/b', 'ITEM-A', 1);
  assert.equal(shop.setLine('a', `b/${cartId}`, 'ITEM-A', 1).code, 'cart_not_found');
  assert.equal(shop.setLine('a/b', cartId, 'ITEM-A', 1).ok, true);
});

test('placing an order holds stock once, as the storefront, for the store tenant', async () => {
  const { shop, fakes, cartId } = setup();
  const [a, b] = await Promise.all([shop.placeOrder(SLUG, cartId), shop.placeOrder(SLUG, cartId)]);
  assert.equal(a.ok, true);
  assert.deepEqual(a, b);
  assert.deepEqual(await shop.placeOrder(SLUG, cartId), a);
  assert.equal(fakes.calls.stock.length, 1);
  const { context, input } = fakes.calls.stock[0];
  assert.equal(context.tenantId, 't_demo_trading');
  assert.equal(context.caller.service, 'storefront');
  assert.match(context.requestId, /^[0-9A-HJKMNP-TV-Z]{26}$/);
  assert.equal(input.lines[0].quantity, '2');
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 3).code, 'cart_locked');
});

test('short stock refuses the order, holds nothing and unlocks the cart', async () => {
  const { shop, fakes, cartId } = setup();
  shop.setLine(SLUG, cartId, 'ITEM-A', 11);
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'out_of_stock');
  assert.equal(fakes.held.size, 0);
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).ok, true);
});

test('a lost reply is looked up with the same key, never reserved twice', async () => {
  const { shop, fakes, cartId, operations } = setup();
  fakes.faults.push('lost_after');
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true);
  assert.deepEqual(operations(), ['reserve_stock', 'get_outcome']);
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 2);
});

test('a call that never arrived stays pending, then is resent under the same key', async () => {
  const { shop, fakes, cartId, operations } = setup();
  fakes.faults.push('lost_before');
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending');
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true);
  assert.deepEqual(operations(), ['reserve_stock', 'get_outcome', 'get_outcome', 'reserve_stock']);
  assert.equal(new Set(fakes.calls.stock.map((c) => c.input.idempotencyKey)).size, 1);
});

test('an unknown or unreadable outcome keeps the order pending and cannot be paid', async () => {
  const unknown = setup();
  unknown.fakes.faults.push('unknown');
  assert.equal((await unknown.shop.placeOrder(SLUG, unknown.cartId)).code, 'order_pending');
  assert.equal((await unknown.shop.startPayment(SLUG, unknown.cartId)).code, 'order_not_placed');
  for (const call of [async () => { throw new Error('down'); }, async () => ({ ok: false, error: { code: 'something_new' } }), async () => ({})]) {
    const { shop, cartId } = setup({ stock: { call } });
    assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending');
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).code, 'cart_locked');
  }
});

test('a refused lookup never unlocks the cart, because the hold may exist', async () => {
  const call = async ({ operation }) => {
    if (operation === 'reserve_stock') throw new Error('timeout');
    return { ok: false, error: { code: 'permission_denied' } };
  };
  const { shop, cartId } = setup({ stock: { call } });
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending');
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending');
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).code, 'cart_locked');
});

test('payment hands off a contract-shaped checkout with the books-side amount', async () => {
  const { shop, fakes, cartId } = setup({ figures: { forOrder: async () => ({ minor: 57000, currency: 'EGP' }) } });
  const order = await shop.placeOrder(SLUG, cartId);
  const paid = await shop.startPayment(SLUG, cartId);
  assert.equal(paid.redirectUrl, 'https://pay.example.com/session/fake1');
  await shop.startPayment(SLUG, cartId);
  const [first, second] = fakes.calls.payments;
  assert.deepEqual(first, second);
  assert.equal(first.tenantId, 't_demo_trading');
  assert.deepEqual(first.request.amount, { minor: 57000, currency: 'EGP' });
  assert.deepEqual(first.request.links, [{ entity: 'sales_order', id: order.orderId }]);
  const schema = load('../../../contracts/connector-payments.schema.json').$defs.checkout_request;
  assert.deepEqual(Object.keys(first.request).sort(), [...schema.required].sort());
  assert.match(first.request.return_path, new RegExp(schema.properties.return_path.pattern));
  assert.ok(first.request.expires_in_s >= 300 && first.request.expires_in_s < 30 * 60);
});

test('payment fails closed on a bad amount, a failing port or an untrusted page', async () => {
  const session = (hosted_url, expires_at = '2026-01-01T10:20:00Z') => ({ payments: { createCheckout: async () => ({ hosted_url, expires_at }) } });
  const bad = [
    { figures: { forOrder: async () => ({ minor: 0, currency: 'EGP' }) } },
    { figures: { forOrder: async () => ({ minor: 10.5, currency: 'EGP' }) } },
    { figures: { forOrder: async () => ({ minor: 100, currency: 'QAR' }) } },
    { figures: { forOrder: async () => { throw new Error('down'); } } },
    { payments: { createCheckout: async () => { throw new Error('down'); } } },
    session('http://pay.example.com/x'),
    session('https://pay.example.com.evil.test/x'),
    session('https://user@pay.example.com/x'),
    session('https://pay.example.com:8443/x'),
    session('https://pay.example.com/x', '2026-01-02T10:00:00Z'),
    session('https://pay.example.com/x', 'soon'),
  ];
  for (const overrides of bad) {
    const { shop, cartId } = setup(overrides);
    await shop.placeOrder(SLUG, cartId);
    assert.deepEqual(await shop.startPayment(SLUG, cartId), { ok: false, code: 'payment_unavailable' });
  }
});

test('an expired hold cannot be paid; the shopper can order again', async () => {
  const { shop, fakes, clock, cartId } = setup();
  const first = await shop.placeOrder(SLUG, cartId);
  clock.t += 31 * 60 * 1000;
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'hold_expired');
  assert.equal(fakes.calls.payments.length, 0);
  assert.notEqual((await shop.placeOrder(SLUG, cartId)).orderId, first.orderId);
});

test('a cart with a checkout is never reset when the hold ends, because it may be paid', async () => {
  for (const overrides of [{}, { payments: { createCheckout: async () => { throw new Error('reply lost'); } } }]) {
    const { shop, fakes, clock, cartId } = setup(overrides);
    await shop.placeOrder(SLUG, cartId);
    await shop.startPayment(SLUG, cartId);
    clock.t += 31 * 60 * 1000;
    for (let i = 0; i < 2; i += 1) {
      assert.equal((await shop.startPayment(SLUG, cartId)).code, 'payment_unknown');
      assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'payment_unknown');
    }
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).code, 'cart_locked');
    assert.equal(fakes.calls.stock.length, 1);
    clock.t += 30 * 24 * 60 * 60 * 1000;
    shop.createCart(SLUG, 'ITEM-A', 1); // cleanup must not drop it either
    assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'payment_unknown');
  }
});

function limited(limits) {
  const configured = { ...stores, [SLUG]: { ...stores[SLUG], ...limits } };
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const fakes = createFakes({ stores: configured, stockOnHand: 1000, now });
  const shop = createStorefront({ stores: configured, now, ...fakes });
  let n = 0;
  const visitor = () => `visitor-${n++}`; // each cart is another shopper's, unless a test says otherwise
  const filled = (who = visitor()) => shop.createCart(SLUG, 'ITEM-A', 1, who).cartId;
  const kept = (list) => list.map((cartId) => shop.view(SLUG, cartId).ok);
  return { shop, fakes, clock, filled, kept };
}

test('one cart holds no more units than the store allows, 20 unless it says otherwise', () => {
  for (const [limits, max] of [[{}, 20], [{ maxUnitsPerCart: 3 }, 3]]) {
    const { shop, filled } = limited(limits);
    const cartId = filled();
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', max + 1).code, 'cart_limit');
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', max - 1).ok, true);
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-B', 2).code, 'cart_limit');
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-B', 1).ok, true);
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-B', 0).ok, true);
  }
});

test('one line has a ceiling of its own, whatever the store allows', () => {
  const { shop, filled } = limited({ maxUnitsPerCart: 5000 });
  assert.equal(shop.setLine(SLUG, filled(), 'ITEM-A', 999).ok, true);
  assert.equal(shop.setLine(SLUG, filled(), 'ITEM-A', 1000).code, 'cart_limit');
});

test('a store has a limit on live stock holds, freed when a hold ends', async () => {
  const { shop, fakes, clock, filled } = limited({ maxOpenHolds: 2 });
  const [a, b, c] = [filled(), filled(), filled()];
  assert.equal((await shop.placeOrder(SLUG, a)).ok, true);
  assert.equal((await shop.placeOrder(SLUG, b)).ok, true);
  assert.equal((await shop.placeOrder(SLUG, c)).code, 'store_busy');
  assert.equal(fakes.calls.stock.length, 2);
  assert.equal((await shop.placeOrder(SLUG, a)).ok, true);
  clock.t += 31 * 60 * 1000;
  assert.equal((await shop.placeOrder(SLUG, c)).ok, true);
});

test('a cart starts with its first item, so a visit alone takes no place', () => {
  const { shop } = setup();
  for (const [itemRef, quantity, code] of [[undefined, 1, 'item_not_found'], ['ITEM-X', 1, 'item_not_found'], ['ITEM-A', undefined, 'invalid_quantity'], ['ITEM-A', 0, 'invalid_quantity'], ['ITEM-A', -1, 'invalid_quantity'], ['ITEM-A', 21, 'cart_limit']]) {
    assert.deepEqual(shop.createCart(SLUG, itemRef, quantity), { ok: false, code }, `${itemRef} ${quantity}`);
  }
  assert.equal(shop.createCart('nope', 'ITEM-A', 1).code, 'store_not_found');
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 3);
  assert.deepEqual(shop.view(SLUG, cartId).lines, [{ itemRef: 'ITEM-A', quantity: 3 }]);
});

test('carts expire', () => {
  const { shop, clock, filled, kept } = limited({ maxCarts: 2 });
  const old = [filled(), filled()];
  clock.t += 2 * 60 * 60 * 1000;
  assert.equal(shop.setLine(SLUG, old[0], 'ITEM-A', 1).code, 'cart_not_found');
  assert.deepEqual(kept([filled(), filled(), ...old]), [true, true, false, false]);
  const { shop: other, clock: later } = limited({ maxCarts: 4 });
  const mine = () => other.createCart(SLUG, 'ITEM-A', 1, 'regular').code;
  assert.deepEqual([mine(), mine()], [undefined, 'visitor_limit']);
  later.t += 2 * 60 * 60 * 1000;
  assert.equal(mine(), undefined); // an ended cart no longer counts against its shopper
});

test('in a full store where everyone has one cart, a second one costs its own shopper the first', () => {
  const { filled, kept } = limited({ maxCarts: 8 });
  const carts = Array.from({ length: 8 }, (_, i) => filled(`shopper-${i}`));
  const second = filled('shopper-7');
  assert.deepEqual(kept([...carts, second]), [true, true, true, true, true, true, true, false, true]);
});

test('addresses that fill a store with carts push out their own, never the shoppers with one', () => {
  const { shop, filled, kept } = limited({ maxCarts: 16 });
  const first = filled('first');
  const attack = ['a', 'b', 'c', 'd'].map((who) => [1, 2, 3, 4].map(() => filled(who)));
  assert.deepEqual(kept([first]), [true]); // older than all of theirs
  const late = [1, 2, 3].map((n) => filled(`late-${n}`));
  assert.deepEqual(kept([first, ...late]), [true, true, true, true]);
  // Sixteen in all: one place each for the four shoppers, three each for the four who took the most.
  assert.deepEqual(attack.map((mine) => kept(mine)), Array(4).fill([false, true, true, true]));
  // Whoever goes on filling it loses another of their own; a request that makes no cart costs nobody one.
  const again = filled('a');
  assert.deepEqual(kept([...attack[0], again, first, ...late]), [false, false, true, true, true, true, true, true, true]);
  shop.createCart(SLUG, 'ITEM-X', 1, 'b');
  assert.deepEqual(kept(attack[1]), [false, true, true, true]);
  assert.equal(shop.createCart('demo-gifts', 'ITEM-A', 1, 'a').ok, true); // another store has places of its own
});

test('a full store never drops a cart with an order, or with one being placed', async () => {
  let answer;
  const { shop, fakes, clock, filled, kept } = limited({ maxCarts: 4, maxOpenHolds: 100 });
  const ordered = [filled(), filled()];
  for (const cartId of ordered) await shop.placeOrder(SLUG, cartId);
  const placing = filled();
  clock.t += 1;
  const waiting = shop.placeOrder(SLUG, placing, () => new Promise((resolve) => { answer = () => resolve(null); }));
  const [a, b] = [filled(), filled()];
  assert.deepEqual(kept([...ordered, placing, a, b]), [true, true, true, false, true]); // the only one without an order
  clock.t += 2 * 60 * 60 * 1000 - 1; // two hours after it was made, its order still not placed
  filled();
  answer();
  assert.equal((await waiting).ok, true);
  assert.equal(shop.view(SLUG, placing).state, 'held');
  assert.equal(fakes.calls.stock.filter((c) => c.operation === 'reserve_stock').length, 3);

  const full = limited({ maxCarts: 1 });
  await full.shop.placeOrder(SLUG, full.filled());
  assert.equal(full.shop.createCart(SLUG, 'ITEM-A', 1, 'late').code, 'store_busy');
});

test('an old cart with a live hold is not removed', async () => {
  const { shop, clock, filled } = limited({});
  const cartId = filled();
  clock.t += 110 * 60 * 1000;
  const order = await shop.placeOrder(SLUG, cartId);
  clock.t += 20 * 60 * 1000;
  shop.createCart(SLUG, 'ITEM-A', 1);
  assert.deepEqual(await shop.placeOrder(SLUG, cartId), order);
});

// A books side whose completed result is the fake's, changed by `change`.
function altered(change) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const fakes = createFakes({ stores, now: () => clock.t });
  const call = async (request) => {
    const reply = await fakes.stock.call(request);
    return reply.ok ? { ...reply, result: { ...reply.result, ...change } } : reply;
  };
  const shop = createStorefront({ stores, now: () => clock.t, ...fakes, stock: { call } });
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
  return { shop, fakes, clock, cartId };
}

test('a shorter hold from the books side is the one that counts', async () => {
  const { shop, fakes, clock, cartId } = altered({ expiresAt: '2026-01-01T10:10:00Z' });
  const order = await shop.placeOrder(SLUG, cartId);
  assert.equal(order.holdExpiresAt, '2026-01-01T10:10:00.000Z');
  assert.deepEqual(await shop.placeOrder(SLUG, cartId), order);
  clock.t += 11 * 60 * 1000;
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'hold_expired');
  assert.equal(fakes.calls.payments.length, 0);
});

test('a payment session fits inside the shorter hold, and a longer hold is not believed', async () => {
  const short = altered({ expiresAt: '2026-01-01T10:10:00Z' });
  await short.shop.placeOrder(SLUG, short.cartId);
  assert.equal((await short.shop.startPayment(SLUG, short.cartId)).ok, true);
  assert.equal(short.fakes.calls.payments[0].request.expires_in_s, 9 * 60);
  const long = altered({ expiresAt: '2026-01-02T10:00:00Z' });
  assert.equal((await long.shop.placeOrder(SLUG, long.cartId)).holdExpiresAt, '2026-01-01T10:30:00.000Z');
});

test('a completed reply that does not match the request leaves the order pending', async () => {
  for (const change of [
    { idempotencyKey: 'another-key' }, { idempotencyKey: undefined }, { operation: 'release_stock' }, { operation: undefined },
    { reservationId: 7 }, { reservationId: '' }, { expiresAt: undefined }, { expiresAt: 'soon' },
  ]) {
    const { shop, cartId } = altered(change);
    assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending', JSON.stringify(change));
    assert.equal((await shop.startPayment(SLUG, cartId)).code, 'order_not_placed');
  }
});

test('an item that left the store can be removed from a cart, and only that', async () => {
  const table = { ...stores, [SLUG]: { ...stores[SLUG], items: { ...stores[SLUG].items } } };
  const shop = createStorefront({ stores: table, ...createFakes({ stores: table }) });
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 1);
  shop.setLine(SLUG, cartId, 'ITEM-B', 1);
  delete table[SLUG].items['ITEM-A'];
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 2).code, 'item_not_found');
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'item_not_found');
  assert.deepEqual(shop.setLine(SLUG, cartId, 'ITEM-A', 0).lines, [{ itemRef: 'ITEM-B', quantity: 1 }]);
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 0).code, 'item_not_found');
});

test('every refusal code has Arabic and English text', () => {
  const source = readFileSync(new URL('./service.mjs', import.meta.url), 'utf8');
  const codes = new Set([...source.matchAll(/refuse\(([^()]*(?:\([^()]*\))?[^()]*)\)/g)].flatMap((m) => [...m[1].matchAll(/'([a-z]+(?:_[a-z]+)+)'/g)].map((c) => c[1])));
  codes.delete('insufficient_stock'); // the incoming code, not one we return
  const http = readFileSync(new URL('./http.mjs', import.meta.url), 'utf8');
  for (const [, code] of http.matchAll(/'([a-z]+(?:_[a-z]+)+|unavailable)'/g)) if (!STATES.has(code)) codes.add(code);
  for (const lang of ['ar', 'en']) {
    const { couriers, ...messages } = load(`../messages/${lang}.json`);
    delete messages.pages; // texts of the pages, checked in brand.test.mjs
    assert.deepEqual(Object.keys(messages).sort(), [...codes].sort());
    assert.deepEqual(Object.keys(couriers), ['shipping.bosta', 'shipping.aramex']);
  }
});

const capabilities = load('../fixtures/shipping.json');
const TOTAL = { minor: 57123, currency: 'EGP' }; // differs from the item sum: the books side decides
const BOSTA = { country: 'EG', connectionRef: 'con_bosta1' };

// A cart with a held order and, unless told otherwise, a delivery choice.
async function delivered(overrides = {}, choice = BOSTA) {
  const s = setup(overrides);
  assert.equal((await s.shop.chooseDelivery(SLUG, s.cartId, choice)).ok, true);
  assert.equal((await s.shop.placeOrder(SLUG, s.cartId)).ok, true);
  return s;
}
// What a shopper does: look at the total, then confirm it.
const cash = async (shop, cartId) => shop.confirmCashOnDelivery(SLUG, cartId, (await shop.quoteCash(SLUG, cartId)).quoteId);
const totals = (value) => ({ figures: { forOrder: async () => value } });
const couriers = (...list) => ({ shipping: { capabilities: async () => list } });
const bosta = capabilities.t_demo_trading[0];

test('the shipping fixtures have the contract shape', () => {
  const schema = load('../../../contracts/shipping-connector.schema.json').$defs.capability;
  for (const item of Object.values(capabilities).flat()) {
    for (const key of schema.required) assert.ok(key in item, key);
    for (const key of Object.keys(item)) assert.ok(key in schema.properties, key);
    for (const key of ['country', 'environment']) assert.ok(schema.properties[key].enum.includes(item[key]), key);
    const ids = load('../../../contracts/shipping-connector.schema.json').$defs.connectorId.enum;
    assert.ok(ids.includes(item.connectorId), item.connectorId);
  }
});

test('delivery options come from the tenant\'s shipping connections only', async () => {
  const { shop, fakes } = setup();
  assert.deepEqual(await shop.deliveryOptions(SLUG, 'EG'), {
    ok: true,
    options: [
      { connectionRef: 'con_bosta1', courier: 'shipping.bosta', cashOnDelivery: true },
      { connectionRef: 'con_aramex1', courier: 'shipping.aramex', cashOnDelivery: false },
    ],
  });
  assert.deepEqual(fakes.calls.shipping, ['t_demo_trading']);
  assert.equal((await shop.deliveryOptions('nope', 'EG')).code, 'store_not_found');
});

test('a region outside the shipping contract is refused', async () => {
  const { shop, cartId, fakes } = setup();
  for (const country of ['QA', 'SA', 'eg', '', undefined]) {
    assert.equal((await shop.deliveryOptions(SLUG, country)).code, 'region_unsupported');
    assert.equal((await shop.chooseDelivery(SLUG, cartId, { ...BOSTA, country })).code, 'region_unsupported');
  }
  assert.equal((await shop.deliveryOptions('demo-gifts', 'EG')).code, 'delivery_not_offered'); // QAR store
  assert.equal(fakes.calls.shipping.length, 0);
});

test('a connection the contract would not allow is never offered', async () => {
  for (const change of [
    { kind: 'shipment' }, { tenantId: 't_demo_gifts' }, { country: 'QA' }, { connectorId: 'shipping.other' },
    { connectionRef: 'bad ref' }, { environment: 'live', sandboxVerified: false }, { environment: undefined }, { codSupported: 'yes' },
  ]) {
    const { shop } = setup(couriers({ ...bosta, ...change }));
    assert.equal((await shop.deliveryOptions(SLUG, 'EG')).code, 'shipping_unavailable', JSON.stringify(change));
  }
  for (const overrides of [couriers(), couriers(null), { shipping: { capabilities: async () => { throw new Error('down'); } } }, { shipping: undefined }]) {
    const { shop, cartId } = setup(overrides);
    assert.equal((await shop.deliveryOptions(SLUG, 'EG')).code, 'shipping_unavailable');
    assert.equal((await shop.chooseDelivery(SLUG, cartId, BOSTA)).code, 'shipping_unavailable');
  }
});

test('another tenant\'s courier connection cannot be chosen', async () => {
  const { shop, cartId } = setup(couriers({ ...bosta, tenantId: 't_demo_gifts' }));
  assert.equal((await shop.chooseDelivery(SLUG, cartId, BOSTA)).code, 'shipping_unavailable');
});

test('delivery is chosen from the options, before the order is placed', async () => {
  const { shop, fakes, cartId } = setup();
  assert.equal((await shop.chooseDelivery(SLUG, cartId, { country: 'EG', connectionRef: 'con_other' })).code, 'delivery_unavailable');
  assert.equal((await shop.chooseDelivery(SLUG, cartId)).code, 'region_unsupported');
  assert.equal((await shop.chooseDelivery(SLUG, cartId, BOSTA)).ok, true);
  const other = () => shop.chooseDelivery(SLUG, cartId, { country: 'EG', connectionRef: 'con_aramex1' });
  const before = other();
  const placing = shop.placeOrder(SLUG, cartId); // while the courier list is being read
  const after = other();
  assert.deepEqual([(await before).code, (await after).code, (await placing).ok], ['cart_locked', 'cart_locked', true]);
  assert.equal(shop.view(SLUG, cartId).delivery.connectionRef, BOSTA.connectionRef);
  const asked = fakes.calls.shipping.length;
  assert.equal((await shop.chooseDelivery(SLUG, cartId, BOSTA)).code, 'cart_locked');
  assert.equal(fakes.calls.shipping.length, asked); // refused without asking the couriers
});

test('cash on delivery takes the total from the books side, never from the cart', async () => {
  const queries = [];
  const forOrder = async (query) => { queries.push(query); return { ...TOTAL }; };
  const { shop, fakes, cartId } = await delivered({ figures: { forOrder } });
  const first = await cash(shop, cartId);
  assert.deepEqual(first, { ok: true, orderId: queries[0].orderId, amountDue: TOTAL, holdExpiresAt: '2026-01-01T10:30:00.000Z' });
  assert.equal(queries[0].paymentMethod, 'cod');
  assert.deepEqual(queries[0].delivery, { connectionRef: 'con_bosta1' });
  assert.equal(queries[0].tenantId, 't_demo_trading');
  first.amountDue.minor = 1; // the caller's copy: the stored order does not change with it
  assert.deepEqual((await cash(shop, cartId)).amountDue, TOTAL);
  assert.equal(queries.length, 2); // the total shown, and checked again at the confirmation
  assert.equal(fakes.calls.payments.length, 0);
});

test('the cart says until when a cash order can be confirmed: the moment the service itself uses', async () => {
  for (const end of ['2026-01-01T10:30:00Z', '2026-01-01T10:15:00Z']) { // as asked for, and a shorter hold of the books side
    for (const late of [0, 1]) {
      const { shop, clock, cartId } = altered({ expiresAt: end });
      await shop.chooseDelivery(SLUG, cartId, BOSTA);
      await shop.placeOrder(SLUG, cartId);
      const { confirmBy, holdExpiresAt } = shop.view(SLUG, cartId).order;
      assert.equal(Date.parse(holdExpiresAt) - Date.parse(confirmBy), 10 * 60 * 1000);
      const { quoteId } = await shop.quoteCash(SLUG, cartId);
      clock.t = Date.parse(confirmBy) + late;
      const done = await shop.confirmCashOnDelivery(SLUG, cartId, quoteId);
      assert.deepEqual([done.ok, done.code], late ? [false, 'hold_ending'] : [true, undefined], end);
    }
  }
  assert.equal(CONFIRM_MS, 20 * 60 * 1000);
});

test('cash on delivery is refused when the order or the choice does not allow it', async () => {
  const bare = setup();
  assert.equal((await cash(bare.shop, bare.cartId)).code, 'order_not_placed');
  await bare.shop.placeOrder(SLUG, bare.cartId);
  assert.equal((await cash(bare.shop, bare.cartId)).code, 'delivery_required');

  const noCod = await delivered({}, { country: 'EG', connectionRef: 'con_aramex1' });
  assert.equal((await cash(noCod.shop, noCod.cartId)).code, 'cod_unavailable');

  let list = [bosta];
  const changed = await delivered({ shipping: { capabilities: async () => list } });
  list = [{ ...bosta, codSupported: false }]; // changed after the shopper chose it
  assert.equal((await cash(changed.shop, changed.cartId)).code, 'cod_unavailable');
  list = [];
  assert.equal((await cash(changed.shop, changed.cartId)).code, 'shipping_unavailable');
});

test('cash on delivery is off unless the store sets a limit, and the limit holds', async () => {
  for (const codMaxMinor of [undefined, 0, -1, 1.5, '500000']) {
    const configured = { ...stores, [SLUG]: { ...stores[SLUG], codMaxMinor } };
    const shop = createStorefront({ stores: configured, ...createFakes({ stores: configured }) });
    assert.equal((await shop.deliveryOptions(SLUG, 'EG')).options[0].cashOnDelivery, false);
    const { cartId } = shop.createCart(SLUG, 'ITEM-A', 1);
    await shop.chooseDelivery(SLUG, cartId, BOSTA);
    await shop.placeOrder(SLUG, cartId);
    assert.equal((await cash(shop, cartId)).code, 'cod_unavailable');
  }
  const over = await delivered(totals({ minor: 500001, currency: 'EGP' }));
  assert.equal((await cash(over.shop, over.cartId)).code, 'cod_limit');
  assert.equal((await over.shop.startPayment(SLUG, over.cartId)).ok, true); // may still pay online
  const at = await delivered(totals({ minor: 500000, currency: 'EGP' }));
  assert.equal((await cash(at.shop, at.cartId)).ok, true);
});

test('cash on delivery fails closed on a total it cannot trust', async () => {
  for (const value of [{ minor: 0, currency: 'EGP' }, { minor: 10.5, currency: 'EGP' }, { minor: '100', currency: 'EGP' }, { minor: 100, currency: 'QAR' }, null]) {
    const { shop, cartId } = await delivered(totals(value));
    assert.equal((await cash(shop, cartId)).code, 'total_unavailable', JSON.stringify(value));
  }
  const down = await delivered({ figures: { forOrder: async () => { throw new Error('down'); } } });
  assert.equal((await cash(down.shop, down.cartId)).code, 'total_unavailable');
});

test('an order is paid online or in cash, never both', async () => {
  const inCash = await delivered();
  await cash(inCash.shop, inCash.cartId);
  assert.equal((await inCash.shop.startPayment(SLUG, inCash.cartId)).code, 'cod_confirmed');
  assert.equal(inCash.fakes.calls.payments.length, 0);

  const online = await delivered();
  await online.shop.startPayment(SLUG, online.cartId);
  assert.equal((await cash(online.shop, online.cartId)).code, 'payment_started');

  const both = await delivered();
  const { quoteId } = await both.shop.quoteCash(SLUG, both.cartId);
  const results = await Promise.all([both.shop.startPayment(SLUG, both.cartId), both.shop.confirmCashOnDelivery(SLUG, both.cartId, quoteId)]);
  assert.equal(results.filter((r) => r.ok).length, 1);
  assert.equal(both.fakes.calls.payments.length + (results[1].ok ? 1 : 0), 1);
});

test('two confirmations at once give one answer', async () => {
  const { shop, cartId } = await delivered();
  const { quoteId } = await shop.quoteCash(SLUG, cartId);
  const confirm = () => shop.confirmCashOnDelivery(SLUG, cartId, quoteId);
  const [a, b] = await Promise.all([confirm(), confirm()]);
  assert.deepEqual(a, b);
  assert.equal(a.ok, true);
});

test('cash is confirmed only for the total the shopper saw', async () => {
  let minor = 57000;
  const { shop, cartId } = await delivered({ figures: { forOrder: async () => ({ minor, currency: 'EGP' }) } });
  const confirm = (quoteId) => shop.confirmCashOnDelivery(SLUG, cartId, quoteId);
  assert.equal((await confirm()).code, 'quote_needed');
  const first = await shop.quoteCash(SLUG, cartId);
  assert.deepEqual(first.amountDue, { minor: 57000, currency: 'EGP' });
  assert.equal((await shop.quoteCash(SLUG, cartId)).quoteId, first.quoteId);
  assert.equal((await confirm('something-else')).code, 'quote_needed');
  minor = 60000; // the books side changed its figure in between
  assert.equal((await confirm(first.quoteId)).code, 'total_changed');
  const second = await shop.quoteCash(SLUG, cartId);
  assert.equal((await confirm(first.quoteId)).code, 'quote_needed');
  assert.deepEqual((await confirm(second.quoteId)).amountDue, { minor: 60000, currency: 'EGP' });
});

test('a confirmed cash order is kept after the hold ends and cannot be ordered again', async () => {
  const { shop, fakes, clock, cartId } = await delivered();
  const first = await cash(shop, cartId);
  clock.t += 30 * 24 * 60 * 60 * 1000;
  shop.createCart(SLUG, 'ITEM-A', 1);
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'cod_confirmed');
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'cod_confirmed');
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).code, 'cart_locked');
  assert.deepEqual(await cash(shop, cartId), first);
  assert.equal(fakes.calls.stock.length, 1);
});

test('a hold that ended cannot be confirmed for cash, also when it ends during the call', async () => {
  const late = await delivered();
  const seen = await late.shop.quoteCash(SLUG, late.cartId);
  late.clock.t += 31 * 60 * 1000;
  assert.equal((await late.shop.confirmCashOnDelivery(SLUG, late.cartId, seen.quoteId)).code, 'hold_expired');
  let asked = 0;
  const s = await delivered({ figures: { forOrder: async () => { if (asked++) s.clock.t += 31 * 60 * 1000; return TOTAL; } } });
  const { quoteId } = await s.shop.quoteCash(SLUG, s.cartId);
  assert.equal((await s.shop.confirmCashOnDelivery(SLUG, s.cartId, quoteId)).code, 'hold_expired');
});

test('a store keeps only so many confirmed cash orders, and online payment stays open', async () => {
  const configured = { ...stores, [SLUG]: { ...stores[SLUG], maxCodOrders: 1 } };
  const shop = createStorefront({ stores: configured, ...createFakes({ stores: configured }) });
  const ready = async () => {
    const { cartId } = shop.createCart(SLUG, 'ITEM-A', 1);
    await shop.chooseDelivery(SLUG, cartId, BOSTA);
    await shop.placeOrder(SLUG, cartId);
    return cartId;
  };
  const [a, b] = [await ready(), await ready()];
  const results = await Promise.all([cash(shop, a), cash(shop, b)]);
  assert.deepEqual(results.map((r) => r.code ?? 'ok'), ['ok', 'cod_full']);
  assert.equal((await shop.startPayment(SLUG, b)).ok, true);
});

test('the books side is told the delivery choice for an online payment too', async () => {
  const { shop, fakes, cartId } = await delivered();
  await shop.startPayment(SLUG, cartId);
  assert.equal(fakes.calls.figures[0].paymentMethod, 'online');
  assert.deepEqual(fakes.calls.figures[0].delivery, { connectionRef: 'con_bosta1' });
});

test('a cash confirmation that lands during an online request wins, and no payment page is opened', async () => {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  const forOrder = async ({ paymentMethod }) => { if (paymentMethod === 'online') await held; return TOTAL; };
  const { shop, fakes, cartId } = await delivered({ figures: { forOrder } });
  const online = shop.startPayment(SLUG, cartId);
  assert.equal((await cash(shop, cartId)).ok, true);
  release();
  assert.equal((await online).code, 'cod_confirmed');
  assert.equal(fakes.calls.payments.length, 0);
});

test('a store that ships takes no order without a delivery choice', async () => {
  const fakes = createFakes({ stores: fixtures });
  const shop = createStorefront({ stores: fixtures, ...fakes });
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 1);
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'delivery_not_chosen');
  assert.equal(fakes.calls.stock.length, 0);
  await shop.chooseDelivery(SLUG, cartId, BOSTA);
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true);
  const gifts = shop.createCart('demo-gifts', 'ITEM-A', 1).cartId; // outside the shipping contract
  assert.equal((await shop.placeOrder('demo-gifts', gifts)).ok, true);
});

test('a sandbox courier is offered only where the store allows it', async () => {
  for (const allowSandboxCouriers of [undefined, false, 'true']) {
    const configured = { ...stores, [SLUG]: { ...stores[SLUG], allowSandboxCouriers } };
    const shop = createStorefront({ stores: configured, ...createFakes({ stores: configured }) });
    assert.equal((await shop.deliveryOptions(SLUG, 'EG')).code, 'shipping_unavailable');
  }
  const live = { ...bosta, environment: 'live', sandboxVerified: true };
  const shop = createStorefront({ stores: fixtures, ...createFakes({ stores: fixtures }), ...couriers(live) });
  assert.equal((await shop.deliveryOptions(SLUG, 'EG')).ok, true);
});

test('cash is not confirmed on a hold about to end', async () => {
  const near = await delivered();
  near.clock.t += 20 * 60 * 1000 + 1;
  assert.equal((await cash(near.shop, near.cartId)).code, 'hold_ending');
  const enough = await delivered();
  enough.clock.t += 20 * 60 * 1000;
  assert.equal((await cash(enough.shop, enough.cartId)).ok, true);
});

test('online payment is refused when the chosen courier is gone', async () => {
  let list = [bosta];
  const { shop, fakes, cartId } = await delivered({ shipping: { capabilities: async () => list } });
  list = [{ ...bosta, connectionRef: 'con_new1' }];
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'delivery_unavailable');
  assert.equal(fakes.calls.payments.length, 0);
});

test('a failed checkout still rules out cash, because a payment session may exist', async () => {
  const { shop, cartId } = await delivered({ payments: { createCheckout: async () => { throw new Error('reply lost'); } } });
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'payment_unavailable');
  assert.equal((await cash(shop, cartId)).code, 'payment_started');
});

test('requests carry the version of the business-operations contract in this repository', async () => {
  const contract = readFileSync(new URL('../../../contracts/business-operations.md', import.meta.url), 'utf8');
  const { shop, fakes, cartId } = setup();
  await shop.placeOrder(SLUG, cartId);
  assert.equal(fakes.calls.stock[0].context.contractVersion, /^Version: (\S+)$/m.exec(contract)[1]);
});

test('an end time that is not a contract timestamp leaves the order pending', async () => {
  for (const expiresAt of [0, 1234, '2020', '2026-01-01', ['2026-01-01T10:10:00Z']]) {
    const { shop, fakes, cartId } = altered({ expiresAt });
    for (let i = 0; i < 2; i += 1) assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'order_pending', JSON.stringify(expiresAt));
    assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 2); // one hold, never a second one
  }
});

test('a store limit that is not a whole number above zero falls back to the default', async () => {
  for (const bad of ['many', NaN, 0, -1, 2.5, null]) {
    const { shop, filled } = limited({ maxUnitsPerCart: bad, maxOpenHolds: bad });
    assert.equal(shop.setLine(SLUG, filled(), 'ITEM-A', 21).code, 'cart_limit', String(bad));
    for (let i = 0; i < 20; i += 1) assert.equal((await shop.placeOrder(SLUG, filled())).ok, true);
    assert.equal((await shop.placeOrder(SLUG, filled())).code, 'store_busy');
  }
});

test('one visitor gets a quarter of a store\'s carts, stock holds and cash orders, and others go on', async () => {
  const carts = limited({ maxCarts: 8 });
  for (let i = 0; i < 2; i += 1) carts.filled('greedy');
  assert.equal(carts.shop.createCart(SLUG, 'ITEM-A', 1, 'greedy').code, 'visitor_limit');
  assert.equal(carts.shop.createCart(SLUG, 'ITEM-A', 1, 'someone').ok, true);

  const holds = limited({ maxOpenHolds: 4 });
  assert.equal((await holds.shop.placeOrder(SLUG, holds.filled('greedy'))).ok, true);
  assert.equal((await holds.shop.placeOrder(SLUG, holds.filled('greedy'))).code, 'visitor_limit');
  assert.equal((await holds.shop.placeOrder(SLUG, holds.filled('someone'))).ok, true);

  const orders = limited({ maxCodOrders: 4 });
  const order = async (who) => {
    const cartId = orders.filled(who);
    await orders.shop.chooseDelivery(SLUG, cartId, BOSTA);
    await orders.shop.placeOrder(SLUG, cartId);
    return cash(orders.shop, cartId);
  };
  assert.equal((await order('greedy')).ok, true);
  assert.equal((await order('greedy')).code, 'cod_full'); // a confirmed one cannot be finished or cancelled
  for (const who of ['someone', 'another', 'last']) assert.equal((await order(who)).ok, true, who);
  assert.equal((await order('late')).code, 'cod_full'); // the store's own limit gives the same advice
});

test('where cash is the only way to finish, no stock is held for an order cash cannot finish', async () => {
  const cashOnly = { cashOnly: true };
  const table = { ...stores, [SLUG]: { ...stores[SLUG], maxCodOrders: 1 } };
  const { shop, fakes, cartId } = setup({ stores: table });
  assert.equal((await shop.placeOrder(SLUG, cartId, null, cashOnly)).code, 'delivery_not_chosen'); // it may be collected
  const other = shop.createCart(SLUG, 'ITEM-A', 1).cartId;
  for (const cart of [cartId, other]) await shop.chooseDelivery(SLUG, cart, BOSTA);
  assert.equal((await shop.placeOrder(SLUG, cartId, null, cashOnly)).ok, true);
  const { quoteId } = await shop.quoteCash(SLUG, cartId);
  assert.equal((await shop.confirmCashOnDelivery(SLUG, cartId, quoteId)).ok, true);
  assert.equal((await shop.placeOrder(SLUG, other, null, cashOnly)).code, 'cod_full'); // as the confirmation would say
  assert.equal(fakes.calls.stock.length, 1);
});

test('where cash is the only way to finish, a courier that takes none holds no stock', async () => {
  const none = { capabilities: async (tenant) => (await createFakes({ stores }).shipping.capabilities(tenant)).map((c) => ({ ...c, codSupported: false })) };
  const { shop, fakes, cartId } = setup({ shipping: none });
  await shop.chooseDelivery(SLUG, cartId, BOSTA);
  assert.equal((await shop.placeOrder(SLUG, cartId, null, { cashOnly: true })).code, 'cod_unavailable');
  assert.equal(fakes.calls.stock.length, 0);
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true); // it can still be paid online
});

test('a confirmation that waited while the order was cancelled says closed, not that time ran out', async () => {
  let answer = null;
  const forOrder = () => new Promise((resolve) => { answer = () => resolve({ minor: 50000, currency: 'EGP' }); });
  for (const [ends, code] of [
    [async ({ shop, cartId }) => { assert.equal((await shop.cancelOrder(SLUG, cartId)).ok, true); }, 'order_closed'],
    [async ({ shop, clock, cartId }) => { clock.t += 31 * 60 * 1000; assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'hold_expired'); }, 'hold_expired'],
  ]) {
    const made = setup({ figures: { forOrder } });
    await made.shop.chooseDelivery(SLUG, made.cartId, BOSTA);
    await made.shop.placeOrder(SLUG, made.cartId);
    answer = null;
    const confirming = made.shop.confirmCashOnDelivery(SLUG, made.cartId, 'x');
    for (let i = 0; i < 100 && !answer; i += 1) await turn();
    await ends(made);
    answer();
    assert.equal((await confirming).code, code);
  }
});

test('what stops an order is asked again after the person check', async () => {
  const table = { ...stores, [SLUG]: { ...stores[SLUG], maxOpenHolds: 4 } }; // one for each visitor
  const { shop, fakes, cartId } = setup({ stores: table });
  const other = shop.createCart(SLUG, 'ITEM-A', 1).cartId;
  const meanwhile = async () => { assert.equal((await shop.placeOrder(SLUG, other)).ok, true); };
  assert.equal((await shop.placeOrder(SLUG, cartId, meanwhile)).code, 'visitor_limit');
  assert.equal(fakes.calls.stock.length, 1);
});

test('a cancelled order gives the stock back once and unlocks the cart', async () => {
  const { shop, fakes, cartId, operations } = setup();
  const { orderId } = await shop.placeOrder(SLUG, cartId);
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 2);
  const [a, b] = await Promise.all([shop.cancelOrder(SLUG, cartId), shop.cancelOrder(SLUG, cartId)]);
  assert.deepEqual([a, b], [{ ok: true }, { ok: true }]);
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
  assert.deepEqual(operations(), ['reserve_stock', 'release_stock']);
  const { context, input } = fakes.calls.stock[1];
  assert.equal(context.tenantId, 't_demo_trading');
  assert.deepEqual(Object.keys(input).sort(), ['idempotencyKey', 'reason', 'reservationId']);
  assert.equal(input.reason, 'cancelled');
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).ok, true);
  assert.notEqual((await shop.placeOrder(SLUG, cartId)).orderId, orderId);
  assert.equal((await shop.cancelOrder('demo-gifts', cartId)).code, 'cart_not_found');
});

test('a cancellation while the order is being placed is not answered as done', async () => {
  const waits = [];
  const wait = (answer) => new Promise((resolve, reject) => { waits.push({ go: () => resolve(answer), fail: () => reject(new Error('down')) }); });
  let slow = false;
  const { shop, fakes, cartId } = setup({ shipping: { capabilities: () => (slow ? wait([bosta]) : [bosta]) } });
  await shop.chooseDelivery(SLUG, cartId, BOSTA);
  slow = true;
  // The bot check first, then the courier list: the stock is not asked for yet in either.
  const placing = shop.placeOrder(SLUG, cartId, () => wait(null));
  for (let i = 0; i < 2; i += 1) {
    assert.equal((await shop.cancelOrder(SLUG, cartId)).code, 'order_pending', `wait ${i}`);
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 9).code, 'cart_locked'); // what is being placed stays as it was
    assert.equal(fakes.calls.stock.length, 0);
    waits.shift().go();
    await turn();
  }
  assert.equal((await placing).ok, true);
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
  // Two requests at once: one that is refused does not open the cart while the other still waits.
  slow = false;
  const two = [1, 2].map((n) => shop.placeOrder(SLUG, cartId, () => wait(n === 1 ? { ok: false, code: 'check_needed' } : null)));
  waits.shift().go();
  assert.equal((await two[0]).code, 'check_needed');
  assert.equal((await shop.cancelOrder(SLUG, cartId)).code, 'order_pending');
  waits.shift().go();
  assert.equal((await two[1]).ok, true);
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  // Or the first has placed the order and the second would place another after the cancellation.
  const twice = [1, 2].map(() => shop.placeOrder(SLUG, cartId, () => wait(null)));
  waits.shift().go();
  const { orderId } = await twice[0];
  assert.equal((await shop.cancelOrder(SLUG, cartId)).code, 'order_pending');
  waits.shift().go();
  assert.equal((await twice[1]).orderId, orderId);
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
  // A check that refuses or breaks leaves nothing behind that blocks the shopper.
  assert.equal((await shop.placeOrder(SLUG, cartId, async () => ({ ok: false, code: 'check_needed' }))).code, 'check_needed');
  const broken = shop.placeOrder(SLUG, cartId, () => wait(null));
  waits.shift().fail();
  await assert.rejects(broken, /down/);
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).ok, true);
});

test('a cancellation without a clear answer keeps the order closed and is asked again under the same key', async () => {
  const { shop, fakes, cartId } = await delivered();
  const { quoteId } = await shop.quoteCash(SLUG, cartId);
  fakes.faults.push('lost_before');
  assert.equal((await shop.cancelOrder(SLUG, cartId)).code, 'cancel_pending');
  assert.equal(shop.view(SLUG, cartId).state, 'cancelling');
  for (const go of [() => shop.placeOrder(SLUG, cartId), () => shop.startPayment(SLUG, cartId), () => shop.quoteCash(SLUG, cartId), () => shop.confirmCashOnDelivery(SLUG, cartId, quoteId)]) {
    assert.equal((await go()).code, 'cancel_pending');
  }
  assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 1).code, 'cart_locked');
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
  const releases = fakes.calls.stock.filter((c) => c.operation === 'release_stock');
  assert.equal(new Set(releases.map((c) => c.input.idempotencyKey)).size, 1);
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
});

test('stock that was given back or ran out before counts as released; any other refusal does not', async () => {
  for (const [code, expected] of [['not_found', undefined], ['duplicate_effect', undefined], ['permission_denied', 'cancel_pending'], ['engine_unavailable', 'cancel_pending'], ['new_code', 'cancel_pending']]) {
    const fakes = createFakes({ stores });
    const call = async (request) => (request.operation === 'release_stock' ? { ok: false, error: { code } } : fakes.stock.call(request));
    const { shop, cartId } = setup({ stock: { call } });
    await shop.placeOrder(SLUG, cartId);
    assert.equal((await shop.cancelOrder(SLUG, cartId)).code, expected, code);
  }
});

test('an order that may be paid, is confirmed or is still unclear cannot be cancelled', async () => {
  const online = await delivered();
  await online.shop.startPayment(SLUG, online.cartId);
  assert.equal((await online.shop.cancelOrder(SLUG, online.cartId)).code, 'payment_started');
  const confirmed = await delivered();
  await cash(confirmed.shop, confirmed.cartId);
  assert.equal((await confirmed.shop.cancelOrder(SLUG, confirmed.cartId)).code, 'cod_confirmed');
  const unclear = setup();
  unclear.fakes.faults.push('unknown');
  await unclear.shop.placeOrder(SLUG, unclear.cartId);
  assert.equal((await unclear.shop.cancelOrder(SLUG, unclear.cartId)).code, 'order_pending');
  for (const s of [online, confirmed, unclear]) assert.equal(s.fakes.calls.stock.some((c) => c.operation === 'release_stock'), false);
});

test('a cancellation that lands during a payment or a cash confirmation wins', async () => {
  for (const pay of [(s) => s.shop.startPayment(SLUG, s.cartId), (s, q) => s.shop.confirmCashOnDelivery(SLUG, s.cartId, q)]) {
    let answer;
    let wait = null;
    const s = await delivered({ figures: { forOrder: async () => { await wait; return TOTAL; } } });
    const { quoteId } = await s.shop.quoteCash(SLUG, s.cartId);
    wait = new Promise((resolve) => { answer = resolve; });
    const paying = pay(s, quoteId);
    assert.deepEqual(await s.shop.cancelOrder(SLUG, s.cartId), { ok: true });
    answer();
    assert.equal((await paying).ok, false);
    assert.equal(s.fakes.calls.payments.length, 0);
    assert.equal(s.shop.view(SLUG, s.cartId).state, 'open');
  }
});

test('a courier that is gone is found before stock is held, and another one can be chosen', async () => {
  let list = [bosta];
  const { shop, fakes, cartId } = setup({ shipping: { capabilities: async () => list } });
  await shop.chooseDelivery(SLUG, cartId, BOSTA);
  list = [{ ...bosta, connectionRef: 'con_new1' }];
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'delivery_unavailable');
  assert.equal(fakes.calls.stock.length, 0);
  assert.equal(shop.view(SLUG, cartId).delivery, null);
  assert.equal((await shop.chooseDelivery(SLUG, cartId, { country: 'EG', connectionRef: 'con_new1' })).ok, true);
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true);
});

test('a courier list that cannot be read, or that changes between two clicks, costs nobody the choice or the order', async () => {
  const answers = [];
  const { shop, fakes, cartId } = setup({ shipping: { capabilities: async () => answers.shift()() } });
  const lists = { has: () => [bosta], gone: () => [{ ...bosta, connectionRef: 'con_new1' }], down: () => { throw new Error('down'); } };
  answers.push(lists.has, lists.down);
  await shop.chooseDelivery(SLUG, cartId, BOSTA);
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'shipping_unavailable');
  assert.equal(shop.view(SLUG, cartId).delivery.connectionRef, BOSTA.connectionRef);
  for (const order of [['has', 'gone'], ['gone', 'has']]) {
    answers.push(...order.map((name) => lists[name]));
    const both = await Promise.all(order.map(() => shop.placeOrder(SLUG, cartId)));
    const placed = both.find((r) => r.ok);
    assert.deepEqual(both[1], placed, String(order)); // the second click joins an order the first one made
    const { order: made, delivery } = shop.view(SLUG, cartId);
    assert.deepEqual([made.orderId, delivery.connectionRef], [placed.orderId, BOSTA.connectionRef]); // never an order without its courier
    await shop.cancelOrder(SLUG, cartId);
  }
  assert.equal(fakes.calls.stock.filter((c) => c.operation === 'reserve_stock').length, 2);
});

test('a choice the caller changes while it is checked is stored as it was asked', async () => {
  const { shop, cartId } = setup();
  const choice = { ...BOSTA };
  const pending = shop.chooseDelivery(SLUG, cartId, choice);
  choice.country = 'QA';
  await pending;
  assert.equal(shop.view(SLUG, cartId).delivery.country, 'EG');
});

test('a reply that comes after the hold ended never touches the newer order', async () => {
  const replies = [];
  const fakes = createFakes({ stores });
  const call = (request) => new Promise((resolve) => { replies.push(async () => resolve(await fakes.stock.call(request))); });
  const { shop, clock, cartId } = setup({ stock: { call } });
  const first = shop.placeOrder(SLUG, cartId);
  clock.t += 31 * 60 * 1000;
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'hold_expired');
  const second = shop.placeOrder(SLUG, cartId);
  await replies[1]();
  const { orderId } = await second;
  await replies[0]();
  assert.equal((await first).code, 'hold_expired');
  assert.equal((await shop.placeOrder(SLUG, cartId)).orderId, orderId);
});

test('a late answer to a cancellation never touches the newer order', async () => {
  const fakes = createFakes({ stores });
  let answer;
  const call = (request) => (request.operation === 'release_stock' ? new Promise((resolve) => { answer = async () => resolve(await fakes.stock.call(request)); }) : fakes.stock.call(request));
  const { shop, clock, cartId } = setup({ stock: { call } });
  await shop.placeOrder(SLUG, cartId);
  const cancelling = shop.cancelOrder(SLUG, cartId);
  clock.t += 31 * 60 * 1000;
  assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'hold_expired');
  const { orderId } = await shop.placeOrder(SLUG, cartId);
  await answer();
  await cancelling;
  assert.equal(shop.view(SLUG, cartId).order.orderId, orderId);
});

test('a port that never answers is given up on, and every answer stays a refusal', async () => {
  const never = () => new Promise(() => {});
  const hung = setup({ stock: { call: never }, portMs: 10 });
  assert.equal((await hung.shop.placeOrder(SLUG, hung.cartId)).code, 'order_pending');
  const noCourier = setup({ shipping: { capabilities: never }, portMs: 10 });
  assert.equal((await noCourier.shop.deliveryOptions(SLUG, 'EG')).code, 'shipping_unavailable');
  const noTotal = await delivered({ figures: { forOrder: never }, portMs: 10 });
  assert.equal((await cash(noTotal.shop, noTotal.cartId)).code, 'total_unavailable');
  const noPage = await delivered({ payments: { createCheckout: never }, portMs: 10 });
  assert.equal((await noPage.shop.startPayment(SLUG, noPage.cartId)).code, 'payment_unavailable');
});

test('near the end of the hold the shopper is told to order again, not to try the payment page', async () => {
  const { shop, clock, cartId } = await delivered();
  clock.t += 25 * 60 * 1000;
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'hold_ending');
  assert.deepEqual(await shop.cancelOrder(SLUG, cartId), { ok: true });
});

test('a refusal that ends the cash way sends the shopper to the store, not to a page that may be closed', () => {
  for (const [lang, end] of [['en', /Contact the store\.$/], ['ar', /تواصل مع المتجر\.$/]]) {
    const texts = load(`../messages/${lang}.json`);
    for (const code of ['cod_full', 'cod_limit', 'cod_unavailable', 'delivery_required', 'payment_closed']) assert.match(texts[code] ?? '', end, `${lang} ${code}`);
    for (const code of ['cod_full', 'cod_limit', 'cod_unavailable', 'delivery_required']) assert.doesNotMatch(texts[code] ?? '', /online|إلكتروني/i, `${lang} ${code}`);
  }
});
