import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { LIMITS } from './limits.mjs';
import { GIFTS, add, heading, setup, stores, with1, words } from './test-browser.mjs';

const capabilities = JSON.parse(readFileSync(new URL('../fixtures/shipping.json', import.meta.url), 'utf8')).t_demo_trading;
const couriers = (list) => ({ shipping: { capabilities: async () => list } });
const TOTAL = 57123; // not the sum of the items: the books side decides
const total = (minor) => ({ figures: { forOrder: async () => ({ minor: minor(), currency: 'EGP' }) } });

const choose = (shopper, fields = {}, lang = 'en') => shopper.post(`/checkout/order?lang=${lang}`, { connectionRef: 'con_bosta1', check: 'person-1', ...fields });
const press = (shopper, step, fields = {}) => shopper.post(`/checkout/${step}?lang=en`, fields);
const quoteIn = (html) => /name="quoteId" value="([^"]+)"/.exec(html)?.[1];
const forms = (html) => [...html.matchAll(/action="([^"?]+)/g)].map((m) => m[1]);
const state = async (shopper) => JSON.parse((await shopper.open('/v1/cart')).html).state;

test('a visitor without scripts goes from the cart to a placed cash on delivery order, in either language', async () => {
  for (const [lang, money, placed] of [['ar', '571.23 ج.م', 'طلبك مؤكد'], ['en', 'EGP 571.23', 'Your order is confirmed']]) {
    const { browser, calls } = setup({ ports: total(() => TOTAL) });
    const shopper = browser();
    const q = lang === 'ar' ? '' : '?lang=en';
    const cart = await add(shopper, 'ITEM-A', 2, lang);
    assert.ok(cart.html.includes(`href="/checkout${q}"`));
    const delivery = await shopper.open(`/checkout${q}`);
    assert.match(delivery.html, /type="radio" name="connectionRef" value="con_bosta1"/);
    assert.match(words(delivery.html), lang === 'ar' ? /الدفع عند الاستلام/ : /Cash on delivery/);
    const confirm = await choose(shopper, {}, lang);
    assert.equal(confirm.status, 200);
    assert.ok(words(confirm.html).includes(money), words(confirm.html));
    assert.equal(await state(shopper), 'held'); // seen, not confirmed
    const done = await shopper.post(`/checkout/confirm${q}`, { quoteId: quoteIn(confirm.html) });
    assert.equal(done.from.headers.get('location'), `/checkout${q}`);
    assert.equal(heading(done.html), placed);
    assert.ok(words(done.html).includes(money));
    assert.equal(await state(shopper), 'cash_confirmed');
    assert.deepEqual(forms(done.html), []);
    assert.equal(calls.stock.filter((c) => c.operation === 'reserve_stock').length, 1);
    assert.equal((await shopper.open(`/checkout${q}`)).html, done.html); // opening it again changes nothing
    assert.ok((await shopper.open(`/cart${q}`)).html.includes(`href="/checkout${q}"`)); // and it can be found again
  }
});

test('an empty cart has no checkout, and an expired one says so', async () => {
  const { browser, clock } = setup();
  const shopper = browser();
  assert.match(words((await shopper.open('/checkout?lang=en')).html), /Your cart is empty/);
  assert.doesNotMatch((await shopper.open('/cart?lang=en')).html, /\/checkout/);
  await add(shopper);
  clock.t += 2 * 60 * 60 * 1000;
  for (const answer of [await shopper.open('/checkout?lang=en'), await choose(shopper)]) {
    assert.deepEqual([answer.status, heading(answer.html)], [404, 'Your cart has expired']);
    assert.match(answer.html, /<main[\s\S]*href="\/\?lang=en"/); // there is no cart to go back to
  }
});

test('only couriers that take cash are offered; the choice is the person\'s and stays chosen', async () => {
  const both = [capabilities[0], { ...capabilities[1], codSupported: true }];
  const shopper = setup({ ports: couriers(both) }).browser();
  await add(shopper);
  const { html } = await shopper.open('/checkout?lang=en');
  assert.equal(html.match(/type="radio"/g).length, 2);
  assert.doesNotMatch(html, / checked/);
  const none = await shopper.post('/checkout/order?lang=en', { check: 'person-1' });
  assert.equal(none.status, 409);
  assert.match(words(none.html), /Choose a delivery option/);
  assert.match(none.html, /<fieldset[^>]*aria-describedby="wrong-delivery"/);
  assert.match(words((await choose(shopper, { connectionRef: 'con_aramex1', check: 'nobody' })).html), /Confirm that you are a person/);
  assert.match((await shopper.open('/checkout?lang=en')).html, /value="con_aramex1" checked/);

  // Another choice that is gone, or a figure in the form: nothing is ordered with the choice made before.
  const gone = await choose(shopper, { connectionRef: 'con_gone1' });
  assert.equal(gone.status, 409);
  assert.match(words(gone.html), /no longer available/);
  assert.equal((await choose(shopper, { amountDue: 1 })).status, 400);
  assert.equal(await state(shopper), 'open');

  const one = setup().browser(); // the other courier takes no cash
  await add(one);
  const single = (await one.open('/checkout?lang=en')).html;
  assert.equal(single.match(/type="radio"/g).length, 1);
  assert.match(single, /value="con_bosta1" checked/);
  const cashless = setup({ ports: couriers([capabilities[1]]) }).browser();
  await add(cashless);
  const refused = await cashless.open('/checkout?lang=en');
  assert.deepEqual([refused.status, heading(refused.html)], [409, 'Cash on delivery is not available']);
});

test('a store without delivery, or whose couriers do not answer, says so before anything is held', async () => {
  const gifts = setup().browser(GIFTS);
  await add(gifts);
  const none = await gifts.open('/checkout?lang=en');
  assert.deepEqual([none.status, heading(none.html)], [409, 'Delivery is not available']);
  assert.match(none.html, /<main[\s\S]*href="\/cart\?lang=en"/);
  const silent = setup({ ports: { shipping: { capabilities: async () => { throw new Error('down'); } } } }).browser();
  await add(silent);
  const down = await silent.open('/checkout?lang=en');
  assert.deepEqual([down.status, heading(down.html)], [503, 'Delivery is not available']);
  assert.match(down.html, /<main[\s\S]*href="\/checkout\?lang=en"/); // waiting may help here
});

test('sold out meanwhile, store closed: a page of its own, and the cart is still there', async () => {
  const soldOut = setup();
  const shopper = soldOut.browser();
  await add(shopper, 'ITEM-A', 20);
  soldOut.ports.stock.call = async () => ({ ok: false, error: { code: 'insufficient_stock' } });
  const out = await choose(shopper);
  assert.deepEqual([out.status, heading(out.html)], [409, 'Not enough left in stock']);
  assert.match(out.html, /<main[\s\S]*href="\/cart\?lang=en"/);
  assert.match((await shopper.open('/cart?lang=en')).html, /value="20"/); // still open to change

  const closed = setup({ real: true }).browser(); // an Egyptian store without a named e-receipt issuer (ADR-0076 item 10)
  await add(closed);
  const shut = await choose(closed);
  assert.deepEqual([shut.status, heading(shut.html)], [409, 'The store is closed']);

});

test('an item that is gone, or whose price cannot be read, is not ordered: the cart says which one and what to do', async () => {
  const A = stores['demo-trading'].items['ITEM-A'];
  for (const change of [null, { unitPriceMinor: 99.5 }, { unit: 'furlong' }]) {
    const items = { ...stores['demo-trading'].items };
    const { browser, calls } = setup({ table: with1({ items }) });
    const shopper = browser();
    await add(shopper);
    await add(shopper, 'ITEM-B');
    assert.match((await shopper.open('/cart?lang=en')).html, /Go to checkout/);
    if (change) items['ITEM-A'] = { ...A, ...change };
    else delete items['ITEM-A'];
    // From the cart, from the checkout's address, and from a checkout page that was open before.
    for (const go of [() => shopper.open('/cart?lang=en'), () => shopper.open('/checkout?lang=en').then(({ status, headers }) => ({ status, to: headers.get('location') })), () => choose(shopper)]) {
      const answer = await go();
      if (answer.to) {
        assert.deepEqual([answer.status, answer.to], [303, '/cart?lang=en']);
        continue;
      }
      assert.equal(heading(answer.html), 'Your cart');
      assert.match(words(answer.html), /Remove what is not available, then go to checkout/);
      assert.doesNotMatch(answer.html, /Go to checkout|href="\/checkout/);
    }
    assert.equal(calls.stock.length, 0, 'nothing was held');
    const { html } = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 0 });
    assert.match(html, /Go to checkout/);
    assert.equal(heading((await choose(shopper)).html), 'Confirm your order');
  }
});

test('an item that goes while the order is on its way gets a page of its own, and nothing is held', async () => {
  const items = { ...stores['demo-trading'].items };
  const list = async () => {
    delete items['ITEM-B'];
    return capabilities;
  };
  const { browser, calls } = setup({ table: with1({ items }), ports: { shipping: { capabilities: list } } });
  const shopper = browser();
  await add(shopper);
  await add(shopper, 'ITEM-B');
  const left = await choose(shopper);
  assert.deepEqual([left.status, heading(left.html), calls.stock.length], [404, 'This item is not sold here', 0]);
  assert.match(words(left.html), /Remove it and choose another/);
  assert.match(left.html, /<main[\s\S]*href="\/cart\?lang=en"/);
});

test('an order is not placed when the pages cannot see what is in the cart', async () => {
  const { browser, calls } = setup({ limits: { ...LIMITS, read: { visitor: 2, store: 100, total: 1000 } } });
  const shopper = browser();
  await add(shopper); // two reads: the items and the cart
  assert.equal((await choose(shopper)).status, 429);
  assert.equal(calls.stock.length, 0);
});

test('the total: shown before it is confirmed, and confirmed only as it was shown', async () => {
  let minor = TOTAL;
  const { browser, calls } = setup({ ports: total(() => minor) });
  const shopper = browser();
  await add(shopper);
  const first = await choose(shopper);
  minor = 60000;
  const changed = await press(shopper, 'confirm', { quoteId: quoteIn(first.html) });
  assert.equal(changed.status, 409);
  assert.match(words(changed.html), /The total of your order has changed/);
  assert.match(words(changed.html), /EGP 600\.00/);
  assert.notEqual(quoteIn(changed.html), quoteIn(first.html));
  assert.equal(await state(shopper), 'held');
  for (const fields of [{}, { quoteId: 'x' }, { quoteId: quoteIn(first.html) }]) assert.equal((await press(shopper, 'confirm', fields)).status, 409);
  assert.equal((await press(shopper, 'confirm', { quoteId: quoteIn(changed.html), amountDue: 1 })).status, 400); // no figure from a form
  assert.equal(await state(shopper), 'held');
  assert.equal(heading((await press(shopper, 'confirm', { quoteId: quoteIn(changed.html) })).html), 'Your order is confirmed');
  assert.equal(calls.payments.length, 0);
});

test('a reload, a second click or a return to the page never makes a second order', async () => {
  const { browser, calls } = setup();
  const shopper = browser();
  await add(shopper);
  await choose(shopper);
  const again = await choose(shopper); // the browser sends the form once more
  assert.equal(again.from.headers.get('location'), '/checkout?lang=en');
  assert.deepEqual(forms(again.html), ['/checkout/total', '/checkout/cancel']);
  const seen = await press(shopper, 'total');
  assert.match(words(seen.html), /EGP 250\.00/);
  const quoteId = quoteIn(seen.html);
  const [one, two] = await Promise.all([press(shopper, 'confirm', { quoteId }), press(shopper, 'confirm', { quoteId })]);
  assert.deepEqual([heading(one.html), heading(two.html)], ['Your order is confirmed', 'Your order is confirmed']);
  assert.equal(calls.stock.filter((c) => c.operation === 'reserve_stock').length, 1);
});

test('cancelling gives the cart back; an ended hold starts again from the cart', async () => {
  const { browser, clock } = setup();
  const shopper = browser();
  await add(shopper, 'ITEM-A', 2);
  await choose(shopper);
  const cancelled = await press(shopper, 'cancel');
  assert.equal(cancelled.from.headers.get('location'), '/cart?lang=en');
  assert.match(cancelled.html, /name="quantity" value="2"/);
  await choose(shopper, { check: 'person-2' });
  clock.t += 31 * 60 * 1000;
  const ended = await shopper.open('/checkout?lang=en');
  assert.match(words(ended.html), /The time we held your items has ended/);
  assert.deepEqual(forms(ended.html), ['/checkout/cancel']);
  assert.equal(await state(shopper), 'hold_ended');
  await press(shopper, 'cancel');
  assert.match((await choose(shopper, { check: 'person-3' })).html, /name="quoteId"/);
});

test('an unclear answer is never shown as an order or as a cancellation', async () => {
  const { browser, faults, ports } = setup();
  const shopper = browser();
  await add(shopper);
  const { call } = ports.stock;
  ports.stock.call = async () => { throw new Error('timeout'); };
  const pending = await choose(shopper);
  assert.equal(pending.status, 503);
  assert.match(words(pending.html), /still confirming your order/);
  assert.deepEqual(forms(pending.html), ['/checkout/again']);
  assert.deepEqual(forms((await shopper.open('/checkout?lang=en')).html), ['/checkout/again']);
  ports.stock.call = call;
  assert.match((await press(shopper, 'again')).html, /name="quoteId"/); // the same order, found or sent again
  faults.push('unknown');
  ports.stock.call = async () => { throw new Error('timeout'); };
  const cancelling = await press(shopper, 'cancel');
  assert.equal(cancelling.status, 503);
  assert.match(words(cancelling.html), /still cancelling your order/);
  assert.deepEqual(forms(cancelling.html), ['/checkout/cancel']);
});

test('when cash cannot be taken the page says why and lets the shopper cancel', async () => {
  const over = setup({ ports: total(() => 500001) }).browser();
  await add(over);
  const limit = await choose(over);
  assert.equal(limit.status, 409);
  assert.match(words(limit.html), /limit for cash on delivery/);
  assert.deepEqual(forms(limit.html), ['/checkout/total', '/checkout/cancel']);
  assert.doesNotMatch(limit.html, /quoteId/);

  const { browser, clock } = setup();
  const late = browser();
  await add(late);
  await choose(late);
  clock.t += 21 * 60 * 1000;
  assert.match(words((await press(late, 'total')).html), /nearly over/);
});

test('the page says how long the items are held, from the end the service gave', async () => {
  const { browser, clock } = setup();
  const shopper = browser();
  await add(shopper);
  assert.match(words((await choose(shopper)).html), /Minutes left to confirm: 30/);
  clock.t += 10 * 60 * 1000 + 1000;
  assert.match(words((await press(shopper, 'total')).html), /Minutes left to confirm: 19/);
});

test('an order keeps its page, courier included, when the couriers do not answer; and only the choice asks them', async () => {
  const { browser, ports, calls } = setup();
  const shopper = browser();
  await add(shopper);
  await shopper.open('/cart?lang=en');
  assert.equal(calls.shipping.length, 0);
  const quoteId = quoteIn((await choose(shopper)).html);
  const { capabilities: list } = ports.shipping;
  ports.shipping.capabilities = async () => { throw new Error('down'); };
  const held = await shopper.open('/checkout?lang=en');
  assert.deepEqual([held.status, forms(held.html)], [200, ['/checkout/total', '/checkout/cancel']]);
  assert.match(words(held.html), /Courier Bosta/);
  const down = await press(shopper, 'total');
  assert.equal(down.status, 503);
  assert.match(words(down.html), /Delivery is not available for this store right now/);
  assert.deepEqual(forms(down.html), ['/checkout/total', '/checkout/cancel']); // the shopper is not locked in
  ports.shipping.capabilities = list;
  await press(shopper, 'confirm', { quoteId });
  const asked = calls.shipping.length;
  assert.match(words((await shopper.open('/checkout')).html), /بوسطة/);
  assert.equal(calls.shipping.length, asked);
});

test('no checkout page offers to pay online, and a form from another site does nothing', async () => {
  const shopper = setup().browser();
  await add(shopper);
  const seen = [(await shopper.open('/checkout?lang=en')).html];
  for (const step of ['order', 'again', 'total', 'confirm', 'cancel']) {
    const { status } = await shopper.post(`/checkout/${step}?lang=en`, { connectionRef: 'con_bosta1', check: 'person-1' }, { origin: 'http://evil.test' });
    assert.equal(status, 403, step);
    assert.equal((await shopper.send('PATCH', `/checkout/${step}`)).status, 405);
  }
  assert.equal(await state(shopper), 'open');
  seen.push((await choose(shopper)).html, (await shopper.open('/checkout?lang=en')).html);
  for (const step of ['total', 'confirm', 'cancel', 'again']) assert.equal((await shopper.post(`/checkout/${step}?lang=en`, {}, { origin: 'null' })).status, 403);
  assert.equal(await state(shopper), 'held');
  for (const html of seen) assert.doesNotMatch(words(html), /online|\bcard\b|\btax\b|VAT|invoice/i);
});

test('names are text on the checkout pages, never markup', async () => {
  const evil = { ar: '<img src=x>', en: '<img src=x>' };
  const items = { 'ITEM-A': { ...stores['demo-trading'].items['ITEM-A'], name: evil } };
  const shopper = setup({ table: with1({ items }) }).browser();
  await add(shopper);
  for (const { html } of [await shopper.open('/checkout'), await choose(shopper)]) {
    assert.ok(html.includes('&lt;img src=x&gt;'));
    assert.doesNotMatch(html, /<img/);
  }
});

test('an address of a step opens the checkout when it is typed or reloaded', async () => {
  const shopper = setup().browser();
  await add(shopper);
  for (const step of ['order', 'again', 'total', 'confirm', 'cancel']) assert.match((await shopper.open(`/checkout/${step}?lang=en`)).html, /name="connectionRef"/);
  assert.equal((await shopper.open('/checkout/other?lang=en')).status, 404);
  assert.match((await shopper.open('/checkout/total?lang=en')).html, /href="\/checkout\?lang=ar"/); // the language switch leads to the page itself
});
