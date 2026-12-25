// An item whose published price cannot be read is not sold: not from a page, not over /v1, not in an order that is on
// its way, and no total is asked for it.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { URL } from 'node:url';
import { createFakes } from './fakes.mjs';
import { CURRENCIES, UNITS, priced } from './price.mjs';
import { createStorefront } from './service.mjs';

const load = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const SLUG = 'demo-trading';
const DAMAGED = [{ unitPriceMinor: 99.5 }, { unitPriceMinor: -5 }, { unitPriceMinor: undefined }, { unitPriceMinor: '25000' }, { unitPriceMinor: Number.NaN }, { unit: 'furlong' }, { unit: undefined }];

function setup(ports = {}) {
  const stores = load('../fixtures/stores.json');
  const store = stores[SLUG];
  store.deliveryOptional = true; // an order needs no courier here
  const good = { ...store.items['ITEM-A'] };
  const fakes = createFakes({ stores });
  const shop = createStorefront({ stores, ...fakes, ...ports });
  return { shop, store, calls: fakes.calls, damage: (change) => { store.items['ITEM-A'] = { ...good, ...change }; } };
}

test('every listed currency and unit has a text in both languages, and no text has one that is not listed', () => {
  for (const lang of ['ar', 'en']) {
    const { pages } = load(`../messages/${lang}.json`);
    assert.deepEqual([Object.keys(pages.currency).sort(), Object.keys(pages.per).sort()], [[...CURRENCIES].sort(), [...UNITS].sort()], lang);
  }
  const item = { unitPrice: { minor: 0, currency: 'EGP' }, unit: 'pcs' };
  assert.equal(priced(item), true); // free is a price
  for (const unitPrice of [undefined, null, { minor: 5 }, { minor: 5, currency: 'KWD' }, { minor: 5, currency: 'toString' }]) assert.equal(priced({ ...item, unitPrice }), false);
});

test('an item without a readable price cannot be put in a cart or raised there, only taken out', () => {
  for (const change of DAMAGED) {
    const { shop, damage } = setup();
    const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
    shop.setLine(SLUG, cartId, 'ITEM-B', 1);
    damage(change);
    assert.equal(shop.createCart(SLUG, 'ITEM-A', 1).code, 'item_off_sale');
    for (const quantity of [1, 3, 'abc', 1000]) assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', quantity).code, 'item_off_sale'); // never "enter a number"
    assert.deepEqual(shop.view(SLUG, cartId).lines, [{ itemRef: 'ITEM-A', quantity: 2 }, { itemRef: 'ITEM-B', quantity: 1 }]);
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-B', 2).ok, true); // the rest of the cart goes on
    assert.equal(shop.setLine(SLUG, cartId, 'ITEM-A', 0).ok, true);
  }
});

test('an order with such an item is never placed, and the books side is never asked for its total', async () => {
  for (const change of DAMAGED) {
    const { shop, damage, calls } = setup();
    const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
    damage(change);
    assert.equal((await shop.placeOrder(SLUG, cartId)).code, 'item_off_sale');
    assert.deepEqual([calls.stock.length, calls.figures.length, shop.view(SLUG, cartId).state], [0, 0, 'open']);
  }
});

test('a price damaged after the hold: no total, no confirmation, no payment; the order can be cancelled', async () => {
  const { shop, damage, calls } = setup();
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
  assert.equal((await shop.chooseDelivery(SLUG, cartId, { country: 'EG', connectionRef: 'con_bosta1' })).ok, true);
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true);
  const { quoteId } = await shop.quoteCash(SLUG, cartId);
  assert.equal(calls.figures.length, 1);
  damage({ unitPriceMinor: 99.5 });
  assert.equal((await shop.quoteCash(SLUG, cartId)).code, 'total_unavailable');
  assert.equal((await shop.confirmCashOnDelivery(SLUG, cartId, quoteId)).code, 'total_unavailable');
  assert.equal((await shop.startPayment(SLUG, cartId)).code, 'payment_unavailable');
  assert.deepEqual([calls.figures.length, calls.payments.length], [1, 0]);
  assert.equal((await shop.cancelOrder(SLUG, cartId)).ok, true);
  damage({});
  assert.equal((await shop.placeOrder(SLUG, cartId)).ok, true); // repaired: the cart is still there
});

test('an item the store stops selling after the hold keeps its order and its total', async () => {
  const { shop, store } = setup({ figures: { forOrder: async () => ({ minor: 50000, currency: 'EGP' }) } }); // the books side has its own copy
  const { cartId } = shop.createCart(SLUG, 'ITEM-A', 2);
  await shop.chooseDelivery(SLUG, cartId, { country: 'EG', connectionRef: 'con_bosta1' });
  await shop.placeOrder(SLUG, cartId);
  delete store.items['ITEM-A'];
  const { quoteId } = await shop.quoteCash(SLUG, cartId);
  assert.equal((await shop.confirmCashOnDelivery(SLUG, cartId, quoteId)).ok, true);
});
