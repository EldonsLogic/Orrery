// Buttons of a checkout page that was open before: another tab, or the way back, has moved on meanwhile.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { TRADING, add, capabilities, cartOf, choose, couriers, forms, heading, orderIn, press, quoteIn, setup, state, words } from './test-browser.mjs';

const holds = (calls) => calls.stock.filter((c) => c.operation === 'reserve_stock').length;
const releases = (calls) => calls.stock.filter((c) => c.operation === 'release_stock').length;
const both = { ...couriers([capabilities[0], { ...capabilities[1], codSupported: true }]) };
/** No sentence may say, or let a reader conclude, that nothing was ordered. */
const claims = /nothing was ordered|no open order|not ordered|لم يُطلب|لم يعد لديك طلب/;

/** Two held orders' worth of a story: the first is confirmed in another tab, and a new cart is started. */
async function movedOn(shopper, lang = 'en') {
  await add(shopper, 'ITEM-A', 2, lang);
  const old = await choose(shopper, {}, lang);
  await press(shopper, 'confirm', {}, old.html, lang);
  await add(shopper, 'ITEM-B', 1, lang);
  return old.html;
}

test('an old button of an order that was confirmed leads to that order, and touches nothing of the new cart', async () => {
  for (const [lang, title, facts, contact] of [['en', 'Your order is confirmed', /Quantity: 2[\s\S]*Courier Bosta/, /To change the order, contact the store/], ['ar', 'طلبك مؤكد', /الكمية: 2[\s\S]*شركة التوصيل بوسطة/, /لتعديل الطلب، تواصل مع المتجر/]]) {
    for (const step of ['confirm', 'total', 'cancel', 'again']) {
      for (const heldAgain of [false, true]) {
        const { browser, calls } = setup();
        const shopper = browser();
        const old = await movedOn(shopper, lang);
        if (heldAgain) await choose(shopper, { check: 'person-2' }, lang);
        const before = await cartOf(shopper);
        const { from, status, html } = await press(shopper, step, { quoteId: step === 'confirm' ? quoteIn(old) : undefined }, old, lang);
        assert.equal(from?.headers.get('location'), `/checkout/earlier${lang === 'en' ? '?lang=en' : ''}`, `${step} ${heldAgain}`);
        assert.deepEqual([status, heading(html), forms(html)], [200, title, []]);
        assert.ok(words(html).includes(orderIn(old)), 'the number of the order the page was about');
        assert.match(words(html), facts);
        assert.match(words(html), contact);
        assert.match(html, /hreflang="[a-z]+"/);
        assert.match(html, lang === 'en' ? /href="\/checkout\/earlier\?lang=ar"/ : /href="\/checkout\/earlier\?lang=en"/); // the same page in the other language
        assert.deepEqual(await cartOf(shopper), before);
        assert.deepEqual([holds(calls), releases(calls)], [heldAgain ? 2 : 1, 0]);
      }
    }
  }
});

test('the cart leads to the order this browser confirmed before; nobody else sees it', async () => {
  const { browser } = setup();
  const shopper = browser();
  const old = await movedOn(shopper);
  const cart = await shopper.open('/cart?lang=en');
  assert.match(cart.html, /href="\/checkout\/earlier\?lang=en"/);
  assert.match(words(cart.html), /Open your earlier order/);
  const seen = JSON.stringify(await cartOf(shopper));
  assert.ok(!seen.includes(shopper.cookie.split('=')[1]) && !/visitor|cartId/.test(seen));
  // Every line taken out: the way to the order stays.
  await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-B', quantity: 0 });
  assert.match((await shopper.open('/cart?lang=en')).html, /Your cart is empty[\s\S]*href="\/checkout\/earlier\?lang=en"/);

  const other = browser();
  for (const start of [false, true]) {
    if (start) await add(other);
    const refused = await other.open('/checkout/earlier?lang=en');
    assert.equal(refused.status, 303);
    assert.equal(refused.headers.get('location'), '/checkout?lang=en');
    assert.doesNotMatch((await other.open('/cart?lang=en')).html, /checkout\/earlier/);
  }
  for (const step of ['confirm', 'total', 'cancel', 'again']) { // with the order's number, but not its cart
    const answer = await press(other, step, {}, old);
    assert.equal(answer.status, 409, step);
    assert.ok(!answer.html.includes(orderIn(old)), step);
  }
  assert.equal((await shopper.post('/checkout/earlier?lang=en', {})).status, 405);
});

test('an old button of an order nothing is known about claims nothing about it', async () => {
  for (const [lang, sentence, still] of [['en', /out of date, so its button did nothing/, /If you confirmed an order before, it still stands/], ['ar', /قديمة، فلم ينفّذ زرها شيئا/, /إذا كنت قد أكدت طلبا من قبل، فهو قائم/]]) {
    const { browser, calls, clock } = setup();
    const shopper = browser();
    const old = await movedOn(shopper, lang);
    for (const what of ['two orders later', 'held again', 'empty', 'another session']) {
      clock.t += 60 * 1000; // a new minute for the limit of one address
      if (what === 'two orders later') {
        const second = await choose(shopper, { check: 'person-2' }, lang);
        await press(shopper, 'confirm', {}, second.html, lang);
        await add(shopper, 'ITEM-A', 1, lang);
      }
      if (what === 'held again') await choose(shopper, { check: 'person-3' }, lang);
      if (what === 'empty') {
        await press(shopper, 'cancel', {}, undefined, lang);
        await shopper.post(`/cart/line?lang=${lang}`, { itemRef: 'ITEM-A', quantity: 0 });
      }
      if (what === 'another session') {
        shopper.cookie = '';
        await add(shopper, 'ITEM-A', 1, lang);
      }
      const [before, kept, given] = [await cartOf(shopper), holds(calls), releases(calls)];
      for (const step of ['confirm', 'total', 'cancel', 'again']) {
        const { status, html } = await press(shopper, step, {}, old, lang);
        assert.equal(status, 409, `${what} ${step}`);
        assert.match(html, /role="alert"/);
        assert.match(words(html), sentence, `${what} ${step}`);
        assert.match(words(html), still);
        assert.doesNotMatch(words(html), claims);
        assert.deepEqual(forms(html), { 'held again': ['/checkout/total', '/checkout/cancel'], empty: [] }[what] ?? ['/checkout/order']);
      }
      assert.deepEqual([await cartOf(shopper), holds(calls), releases(calls)], [before, kept, given], what);
    }
  }
});

test('after the cart is gone a page does not send a shopper to order again what was confirmed', async () => {
  for (const [lang, still] of [['en', /If you confirmed an order, it still stands/], ['ar', /إذا كنت قد أكدت طلبا، فهو قائم/]]) {
    const { browser } = setup();
    const shopper = browser();
    await add(shopper, 'ITEM-A', 1, lang);
    const old = await choose(shopper, {}, lang);
    await press(shopper, 'confirm', {}, old.html, lang);
    for (const cookie of ['', '__Host-cart=gone']) {
      shopper.cookie = cookie;
      for (const step of ['confirm', 'total', 'cancel', 'again']) {
        const { status, html } = await press(shopper, step, {}, old.html, lang);
        assert.equal(status, 404);
        assert.match(words(html), still);
      }
    }
  }
});

test('an order cancelled or ended elsewhere: the old page says so, and no button of it holds stock anew', async () => {
  for (const end of ['cancelled', 'ended']) {
    for (const [lang, sentence] of [['en', /That order is closed and was not confirmed\. Choose the delivery to order again/], ['ar', /أُغلق ذلك الطلب ولم يُؤكَّد\. اختر التوصيل لتطلب من جديد/]]) {
      const { browser, calls, clock } = setup({ botCheck: undefined }); // as the local server runs: no person check in the way
      const shopper = browser();
      await add(shopper);
      const old = (await choose(shopper, {}, lang)).html;
      if (end === 'ended') clock.t += 31 * 60 * 1000;
      await press(shopper, 'cancel', {}, old, lang);
      for (const step of ['again', 'total', 'confirm']) {
        const { status, html } = await press(shopper, step, {}, old, lang);
        assert.equal(status, 409, `${end} ${step}`);
        assert.match(html, /role="alert"/);
        assert.match(words(html), sentence);
        assert.deepEqual(forms(html), ['/checkout/order']);
      }
      const twice = await press(shopper, 'cancel', {}, old, lang); // a second click on "Cancel" finds what the first one did
      assert.equal(twice.from?.headers.get('location'), lang === 'en' ? '/cart?lang=en' : '/cart');
      assert.deepEqual([await state(shopper), holds(calls)], ['open', 1]);
      // Ordered again in the other tab: the old page's cancel leaves that order alone.
      await choose(shopper, {}, lang);
      await press(shopper, 'cancel', {}, old, lang);
      assert.equal(await state(shopper), 'held');
      const late = await press(shopper, 'confirm', {}, old, lang);
      assert.match(words(late.html), lang === 'en' ? /its button did nothing/ : /فلم ينفّذ زرها شيئا/);
      assert.doesNotMatch(words(late.html), sentence); // there is an order again
      assert.equal(await state(shopper), 'held');
    }
  }
});

test('an order whose answer was lost: "Try again" goes on with that order only', async () => {
  const { browser, ports, calls } = setup({ botCheck: undefined });
  const shopper = browser();
  await add(shopper);
  const { call } = ports.stock;
  ports.stock.call = async () => { throw new Error('no answer'); };
  const pending = (await choose(shopper)).html;
  assert.deepEqual(forms(pending), ['/checkout/again']);
  ports.stock.call = call;
  assert.match((await press(shopper, 'again', {}, pending)).html, /name="quoteId"/); // the other tab
  await press(shopper, 'cancel');
  const before = holds(calls);
  const { status, html } = await press(shopper, 'again', {}, pending);
  assert.deepEqual([status, heading(html), await state(shopper), holds(calls)], [409, 'Checkout', 'open', before]);
  assert.match(words(html), /That order is closed and was not confirmed/);

  // The second try learns that nothing could be held: that order is closed too, and a third try does not start another.
  ports.stock.call = async () => { throw new Error('no answer'); };
  const lost = (await choose(shopper)).html;
  ports.stock.call = async ({ operation }) => (operation === 'get_outcome' ? { ok: true, result: { status: 'not_found' } } : { ok: false, error: { code: 'insufficient_stock' } });
  assert.equal(heading((await press(shopper, 'again', {}, lost)).html), 'Not enough left in stock');
  ports.stock.call = call;
  assert.match(words((await press(shopper, 'again', {}, lost)).html), /That order is closed and was not confirmed/);
  assert.deepEqual([await state(shopper), holds(calls)], ['open', before]);

  // And with nothing left in the cart there is no delivery to choose.
  await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 0 });
  const bare = await press(shopper, 'again', {}, lost);
  assert.deepEqual([bare.status, heading(bare.html)], [409, 'Your cart']);
  assert.match(words(bare.html), /its button did nothing[\s\S]*Your cart is empty/);
});

test('a cart emptied in another tab is empty on the checkout too, and no item is spoken of that nobody pressed', async () => {
  const { browser, calls } = setup();
  const shopper = browser();
  await add(shopper);
  await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 0 });
  for (const connectionRef of ['', 'con_gone1', 'con_bosta1']) {
    const { status, html } = await choose(shopper, { connectionRef });
    assert.equal(status, 409);
    assert.match(words(html), /Your cart is empty/);
    assert.doesNotMatch(words(html), /That item|nothing was changed|did nothing/);
  }
  assert.equal(calls.stock.length, 0);
});

test('a button that names no order, or something else, does nothing', async () => {
  const { browser, calls } = setup();
  const shopper = browser();
  await add(shopper);
  const { html } = await choose(shopper);
  for (const orderId of [undefined, '', 'x', orderIn(html).toUpperCase()]) {
    for (const step of ['confirm', 'total', 'cancel', 'again']) {
      const answer = await shopper.post(`/checkout/${step}?lang=en`, { ...(orderId !== undefined && { orderId }), ...(step === 'confirm' && { quoteId: quoteIn(html) }) });
      assert.equal(answer.status, 409, `${step} ${orderId}`);
      assert.match(words(answer.html), /its button did nothing/);
    }
  }
  assert.deepEqual([await state(shopper), releases(calls), calls.figures.length], ['held', 0, 1]);
});

test('the order was placed with another courier, or confirmed, in another tab', async () => {
  const { browser, calls } = setup({ ports: both });
  const placed = browser();
  await add(placed);
  const held = await choose(placed);
  const other = await choose(placed, { connectionRef: capabilities[1].connectionRef });
  assert.equal(other.status, 409);
  assert.match(other.html, /role="alert"[\s\S]*already placed with the delivery shown here, so your new choice was not taken\. To choose again, cancel it first/);
  assert.match(words(other.html), /Courier Bosta/);
  assert.deepEqual(forms(other.html), ['/checkout/total', '/checkout/cancel']);
  await press(placed, 'confirm', {}, held.html);
  for (const act of [() => press(placed, 'cancel', {}, held.html), () => press(placed, 'total', {}, held.html), () => choose(placed, { connectionRef: capabilities[1].connectionRef })]) {
    const { status, html } = await act();
    assert.deepEqual([status, heading(html)], [409, 'Your order is confirmed']);
    assert.match(html, /role="alert"[\s\S]*already confirmed[\s\S]*To change it, contact the store/);
    assert.deepEqual(forms(html), []);
  }
  assert.equal(holds(calls), 1);
});

test('an old button while the order is still on its way says that it is on its way', async () => {
  const { browser, ports } = setup();
  const shopper = browser();
  await add(shopper);
  const call = ports.stock.call;
  ports.stock.call = async () => { throw new Error('no answer'); };
  const { html: pending } = await choose(shopper);
  ports.stock.call = call;
  assert.equal(await state(shopper), 'placing');
  for (const orderId of [orderIn(pending), 'old']) {
    for (const step of ['total', 'confirm']) {
      const { html } = await press(shopper, step, { orderId, ...(step === 'confirm' && { quoteId: 'old' }) }, pending);
      assert.match(html, /role="alert"[\s\S]*still confirming your order/);
      assert.doesNotMatch(words(html), /before paying|nothing was ordered/);
      assert.deepEqual(forms(html), ['/checkout/again']);
    }
  }
});

test('over /v1 an order may be named too: it is only compared with the cart\'s own', async () => {
  const { browser, handle, calls } = setup();
  const [mine, theirs] = [browser(), browser()];
  for (const shopper of [mine, theirs]) {
    await add(shopper);
    await choose(shopper, { check: `person-${shopper === mine ? 1 : 2}` });
  }
  const send = async (method, path, body) => {
    const site = `http://${TRADING}`;
    const answer = await handle(new Request(`${site}${path}?lang=en`, { method, body: JSON.stringify(body), headers: { origin: site, cookie: mine.cookie, 'content-type': 'application/json' } }), { address: '203.0.113.7' });
    return [answer.status, (await answer.json()).code];
  };
  const [own, other] = [(await cartOf(mine)).order.orderId, (await cartOf(theirs)).order.orderId];
  for (const orderId of [other, null, 7, {}]) {
    for (const [method, path] of [['POST', '/v1/order'], ['POST', '/v1/order/cash-quote'], ['POST', '/v1/order/cash'], ['DELETE', '/v1/order']]) {
      assert.deepEqual(await send(method, path, { orderId }), [409, 'order_changed'], `${method} ${path}`);
    }
  }
  assert.deepEqual([await state(mine), await state(theirs), releases(calls)], ['held', 'held', 0]);
  assert.deepEqual(await send('DELETE', '/v1/order', { orderId: own }), [200, undefined]);
  assert.deepEqual([await state(mine), await state(theirs)], ['open', 'held']);
});
