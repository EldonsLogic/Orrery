import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { URL } from 'node:url';
import { createFakes } from './fakes.mjs';
import { createStorefront } from './service.mjs';

const load = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const stores = load('../fixtures/stores.json');
const SLUG = 'demo-trading';

function setup(overrides = {}) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const fakes = createFakes({ stores, now });
  const shop = createStorefront({ stores, now, ...fakes, ...overrides });
  const { cartId } = shop.createCart(SLUG);
  shop.setLine(SLUG, cartId, 'ITEM-A', 2);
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
  for (const bad of [-1, 1.5, 1000, '2', NaN]) assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', bad).code, 'invalid_quantity');
  assert.deepEqual(fakes.calls, { stock: [], figures: [], payments: [] });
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
  const { cartId } = shop.createCart(SLUG);
  assert.equal(shop.setLine('demo-outlet', cartId, 'ITEM-A', 1).code, 'cart_not_found');
});

test('a slash in a store slug cannot reach another store\'s cart', () => {
  const two = { a: stores[SLUG], 'a/b': stores[SLUG] };
  const shop = createStorefront({ stores: two, ...createFakes({ stores: two }) });
  const { cartId } = shop.createCart('a/b');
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
    shop.createCart(SLUG); // cleanup must not drop it either
    assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'payment_unknown');
  }
});

function limited(limits) {
  const configured = { ...stores, [SLUG]: { ...stores[SLUG], ...limits } };
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const fakes = createFakes({ stores: configured, stockOnHand: 1000, now });
  const shop = createStorefront({ stores: configured, now, ...fakes });
  const filled = () => {
    const { cartId } = shop.createCart(SLUG);
    shop.setLine(SLUG, cartId, 'ITEM-A', 1);
    return cartId;
  };
  return { shop, fakes, clock, filled };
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

test('carts expire, and a store keeps only so many', () => {
  const { shop, clock, filled } = limited({ maxCarts: 2 });
  const a = filled();
  filled();
  assert.equal(shop.createCart(SLUG).code, 'store_busy');
  assert.equal(shop.createCart('demo-gifts').ok, true);
  clock.t += 2 * 60 * 60 * 1000;
  assert.equal(shop.setLine(SLUG, a, 'ITEM-A', 1).code, 'cart_not_found');
  assert.equal(shop.createCart(SLUG).ok, true);
  assert.equal(shop.createCart(SLUG).ok, true); // both old carts were removed, not only the one read
});

test('an old cart with a live hold is not removed', async () => {
  const { shop, clock, filled } = limited({});
  const cartId = filled();
  clock.t += 110 * 60 * 1000;
  const order = await shop.placeOrder(SLUG, cartId);
  clock.t += 20 * 60 * 1000;
  shop.createCart(SLUG);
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
  const { cartId } = shop.createCart(SLUG);
  shop.setLine(SLUG, cartId, 'ITEM-A', 2);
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

test('every refusal code has Arabic and English text', () => {
  const source = readFileSync(new URL('./service.mjs', import.meta.url), 'utf8');
  const codes = new Set([...source.matchAll(/refuse\(([^()]*(?:\([^()]*\))?[^()]*)\)/g)].flatMap((m) => [...m[1].matchAll(/'([a-z]+(?:_[a-z]+)+)'/g)].map((c) => c[1])));
  codes.delete('insufficient_stock'); // the incoming code, not one we return
  for (const lang of ['ar', 'en']) assert.deepEqual(Object.keys(load(`../messages/${lang}.json`)).sort(), [...codes].sort());
});
