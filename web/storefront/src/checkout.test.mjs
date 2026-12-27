import assert from 'node:assert/strict';
import { test } from 'node:test';
import { texts } from './http.mjs';
import { LIMITS } from './limits.mjs';
import { createPages } from './pages.mjs';
import {
  GIFTS, TOTAL, TRADING, add, capabilities, cartOf, choose, couriers, forms, heading, orderIn, press, quoteIn, setup, state, stores, total, with1, words,
} from './test-browser.mjs';

const copyOf = (table) => JSON.parse(JSON.stringify(table));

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
    const done = await press(shopper, 'confirm', {}, confirm.html, lang);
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

  const answer = Response.json({ ok: false, code: 'store_closed' }, { status: 409 });
  const closed = createPages({ stores, handle: async () => answer });
  const shut = await (await closed(new Request(`http://${TRADING}/?lang=en`))).text();
  assert.equal(heading(shut), 'The store is closed');
});

test('a store that cannot deliver says so in the cart, and never speaks of a delivery to come', async () => {
  for (const [options, host, texts] of [
    [{}, GIFTS, { en: /This store does not offer delivery yet\. Contact the store/, ar: /هذا المتجر لا يوفر التوصيل حالياً\. تواصل مع المتجر/ }],
    [{ real: true }, TRADING, { en: /cannot take your name, phone and address on these pages yet, so it cannot deliver an order\. Contact the store/, ar: /لا يمكن لهذا المتجر تسجيل اسمك وهاتفك وعنوانك في هذه الصفحات بعد، لذا لا يمكنه توصيل أي طلب\. تواصل مع المتجر/ }],
  ]) {
    const { browser, calls } = setup(options);
    for (const lang of ['en', 'ar']) {
      const shopper = browser(host);
      await add(shopper, 'ITEM-A', 1, lang);
      const cart = await shopper.open(`/cart?lang=${lang}`);
      assert.match(words(cart.html), texts[lang]);
      assert.doesNotMatch(words(cart.html), /delivery next|Go to checkout|التوصيل في الخطوة التالية|أكمل الطلب/);
      assert.doesNotMatch(cart.html, /href="\/checkout/);
      for (const answer of [await shopper.open(`/checkout?lang=${lang}`), await choose(shopper, {}, lang)]) {
        assert.deepEqual([answer.status, heading(answer.html)], [409, lang === 'en' ? 'Delivery is not available' : 'التوصيل غير متاح']);
        assert.match(words(answer.html), texts[lang]);
        assert.match(answer.html, /<main[\s\S]*href="\/cart/);
      }
    }
    assert.deepEqual([calls.stock.length, calls.shipping.length], [0, 0], 'nothing is held for an order nobody can deliver');
  }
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

test('a price damaged on the way from the cart to the order, or after it: nothing is placed, nothing is summed', async () => {
  const A = stores['demo-trading'].items['ITEM-A'];
  const items = { ...stores['demo-trading'].items };
  let late = false;
  const shipping = { capabilities: async () => {
    if (late) items['ITEM-A'] = { ...A, unitPriceMinor: 99.5 };
    return capabilities;
  } };
  const { browser, calls } = setup({ table: with1({ items }), ports: { shipping } });
  const shopper = browser();
  await add(shopper);
  await shopper.open('/checkout?lang=en');
  late = true; // after the page looked at the cart, before the service places the order
  const refused = await choose(shopper);
  assert.deepEqual([refused.status, heading(refused.html)], [409, 'An item is not available for now']);
  assert.match(refused.html, /role="alert"[\s\S]*Remove what is not available, then go to checkout[\s\S]*href="\/cart\?lang=en"/);
  assert.deepEqual([calls.stock.length, calls.figures.length, await state(shopper)], [0, 0, 'open']);

  late = false;
  items['ITEM-A'] = A;
  const quoteId = quoteIn((await choose(shopper, { check: 'person-2' })).html);
  assert.equal(calls.figures.length, 1);
  items['ITEM-A'] = { ...A, unitPriceMinor: 99.5 };
  for (const [step, fields] of [['total', {}], ['confirm', { quoteId }]]) {
    const { status, html } = await press(shopper, step, fields);
    assert.equal(status, 503);
    assert.match(words(html), /could not work out your order total/);
    assert.doesNotMatch(html, /class="money"|quoteId/);
    assert.deepEqual(forms(html), ['/checkout/total', '/checkout/cancel']);
  }
  assert.equal(calls.figures.length, 1, 'the books side is not asked again');
  assert.match(words((await press(shopper, 'cancel')).html), /Remove what is not available/);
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

test('a courier that goes between the choice and the order: the page says so, not that nothing was chosen', async () => {
  let asked = 0;
  const both = capabilities.map((c) => ({ ...c, codSupported: true }));
  const shipping = { capabilities: async () => { asked += 1; return both.filter((c) => asked === 1 || c.connectionRef !== 'con_bosta1'); } };
  for (const [lang, gone] of [['en', texts.en.delivery_unavailable], ['ar', texts.ar.delivery_unavailable]]) {
    asked = 0;
    const { browser, calls } = setup({ ports: { shipping } });
    const shopper = browser();
    await add(shopper, 'ITEM-A', 1, lang);
    const refused = await choose(shopper, {}, lang);
    assert.ok(words(refused.html).includes(gone), words(refused.html));
    assert.equal(words(refused.html).includes(texts[lang].delivery_not_chosen), false);
    assert.equal(calls.stock.length, 0);
  }
});

test('the delivery form sent again after a cancel holds stock for a new order, shows its total and confirms nothing', async () => {
  const { browser, calls } = setup({ ports: total(() => TOTAL) });
  const shopper = browser();
  await add(shopper);
  const first = orderIn((await choose(shopper)).html);
  await press(shopper, 'cancel');
  await add(shopper, 'ITEM-A', 3);
  const again = await choose(shopper, { check: 'person-2' });
  assert.ok(orderIn(again.html) && orderIn(again.html) !== first);
  assert.match(words(again.html), /571\.23/);
  assert.equal(calls.stock.at(-1).input.lines[0].quantity, '3'); // what the cart holds now
  const { state: now, order } = await cartOf(shopper);
  assert.deepEqual([now, order.amountDue], ['held', null]);
});

test('a page that was open before cannot put an item without a readable price in the cart', async () => {
  for (const [lang, dir] of [['en', 'ltr'], ['ar', 'rtl']]) {
    const table = copyOf(stores);
    const { browser } = setup({ table });
    const shopper = browser();
    await add(shopper, 'ITEM-B', 2, lang);
    assert.match((await shopper.open(`/product/ITEM-A?lang=${lang}`)).html, /name="quantity"/); // the page that stays open
    table['demo-trading'].items['ITEM-A'].unit = 'crate';
    const refused = await add(shopper, 'ITEM-A', 1, lang);
    assert.equal(refused.status, 409);
    assert.ok(refused.html.includes(`dir="${dir}"`) && words(refused.html).includes(texts[lang].item_off_sale));
    assert.deepEqual((await cartOf(shopper)).lines, [{ itemRef: 'ITEM-B', quantity: 2 }]);
    // So a wrong number for it can only come from an old page, and is never blamed on a field that is not there.
    const wrong = words((await shopper.post(`/cart/line?lang=${lang}`, { itemRef: 'ITEM-A', quantity: 'x' })).html);
    assert.ok(wrong.includes(texts[lang].pages.leftCart));
    assert.equal(wrong.includes(texts[lang].invalid_quantity), false);
  }
});

test('an item named in the other language only is marked on the checkout too', async () => {
  const items = copyOf(stores['demo-trading'].items);
  delete items['ITEM-A'].name.en;
  const shopper = setup({ table: with1({ items }) }).browser();
  await add(shopper);
  const marked = '<li><bdi lang="ar" dir="rtl">قهوة محمصة</bdi> ';
  assert.ok((await shopper.open('/checkout?lang=en')).html.includes(marked));
  assert.ok((await choose(shopper)).html.includes(marked));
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
});

test('the minutes on the page are the minutes the service takes a confirmation for, never the longer hold', async () => {
  const MINUTE = 60 * 1000;
  for (const [lang, minutes, upTo, over] of [['en', /Minutes left to confirm: (\d+)/, /you have up to 20 minutes to confirm/, /nearly over\. Cancel this order and place it again/], ['ar', /الدقائق المتبقية للتأكيد: (\d+)/, /لديك 20 دقيقة على الأكثر للتأكيد/, /أوشكت مدة حجز الأصناف على الانتهاء/]]) {
    for (const wait of [0, 1, 7.5, 18, 19]) {
      const { browser, clock } = setup();
      const shopper = browser();
      await add(shopper);
      assert.match(words((await shopper.open(`/checkout?lang=${lang}`)).html), upTo);
      const placed = await choose(shopper, {}, lang);
      assert.equal(minutes.exec(words(placed.html))[1], '20');
      assert.doesNotMatch(words(placed.html), /30/);
      clock.t += wait * MINUTE;
      const { html } = await press(shopper, 'total', {}, placed.html, lang);
      const left = Number(minutes.exec(words(html))[1]);
      assert.equal(left, Math.floor(20 - wait));
      clock.t += left * MINUTE; // the last moment the page promises
      assert.equal((await press(shopper, 'confirm', {}, html, lang)).status, 200);
      assert.equal(await state(shopper), 'cash_confirmed', `after ${wait}, ${left} left`);
    }
    // Under a minute, or past the end: only the cancel button, and why. No number and no way to a refusal.
    for (const wait of [19.5, 20.5, 29]) {
      let minor = TOTAL;
      const { browser, clock } = setup({ ports: total(() => minor) });
      const shopper = browser();
      await add(shopper);
      const placed = await choose(shopper, {}, lang);
      clock.t += wait * MINUTE;
      minor += 1; // a changed total is not offered either: there is no time left to look at it
      for (const { html } of [await shopper.open(`/checkout?lang=${lang}`), await press(shopper, 'total', {}, placed.html, lang), await press(shopper, 'confirm', {}, placed.html, lang)]) {
        assert.match(html, /role="alert"/);
        assert.equal(heading(html), lang === 'en' ? 'Your order is not finished' : 'طلبك لم يكتمل');
        assert.doesNotMatch(words(html), /new total|الإجمالي الجديد/);
        assert.match(words(html), over, String(wait));
        assert.doesNotMatch(words(html), minutes);
        assert.deepEqual(forms(html), ['/checkout/cancel']);
      }
      await press(shopper, 'cancel', {}, undefined, lang);
      assert.equal(await state(shopper), 'open');
    }
  }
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

test('a checkout form without an origin, or with two, is refused in every state: the pages never make one up', async () => {
  const { browser, page, calls } = setup();
  const shopper = browser();
  await add(shopper);
  const site = `http://${TRADING}`;
  const everyStep = async (body) => {
    for (const origin of [undefined, '', `${site}, ${site}`]) {
      for (const step of ['order', 'again', 'total', 'confirm', 'cancel']) {
        const headers = { cookie: shopper.cookie, 'content-type': 'application/x-www-form-urlencoded', ...(origin !== undefined && { origin }) };
        const { status } = await page(new Request(`${site}/checkout/${step}`, { method: 'POST', body, headers }), { address: '203.0.113.7' });
        assert.equal(status, 403, `${step} ${origin}`);
      }
    }
  };
  await everyStep('connectionRef=con_bosta1&check=person-1');
  assert.deepEqual([await state(shopper), calls.stock.length, calls.figures.length], ['open', 0, 0]);
  const quoteId = quoteIn((await choose(shopper)).html);
  await everyStep(`quoteId=${quoteId}`);
  assert.equal(await state(shopper), 'held');
});

test('a damaged total is never printed and cannot be confirmed', async () => {
  for (const amount of [{ minor: 571.5 }, { minor: -5 }, { minor: 0 }, { minor: '57123' }, { minor: Number.NaN }, {}, { minor: 57123, currency: 'KWD' }, { minor: 57123, currency: undefined }]) {
    const shopper = setup({ ports: { figures: { forOrder: async () => ({ currency: 'EGP', ...amount }) } } }).browser();
    await add(shopper);
    const { status, html } = await choose(shopper);
    assert.equal(status, 503, JSON.stringify(amount));
    assert.match(words(html), /could not work out your order total/);
    assert.doesNotMatch(html, /class="money"|quoteId|NaN|undefined|KWD/);
    assert.doesNotMatch(words(html), /57/);
    assert.deepEqual(forms(html), ['/checkout/total', '/checkout/cancel']);
  }
});

test('the checkout writes its own refusals and failures to the log, without a word of the shopper', async () => {
  const none = setup({ ports: couriers([{ ...capabilities[0], codSupported: false }]) });
  const shopper = none.browser();
  await add(shopper);
  assert.equal((await shopper.open('/checkout?lang=en&note=secret-word')).status, 409);
  assert.deepEqual(none.log, [{ event: 'storefront_page', store: 'demo-trading', status: 409, code: 'cod_unavailable' }]);
  const lines = [];
  const { browser, log, clock } = setup({ log: (entry) => lines.push(entry) });
  const buyer = browser();
  await add(buyer);
  await choose(buyer, { check: 'person-secret', note: 'secret-word' });
  await choose(buyer);
  await press(buyer, 'confirm', { quoteId: 'secret-word' });
  await press(buyer, 'cancel');
  clock.t += 1000;
  await buyer.open('/checkout/secret-word');
  assert.ok(lines.length > 5);
  assert.deepEqual(log.map(({ code }) => code), ['page_not_found']);
  assert.doesNotMatch(JSON.stringify([lines, log]), new RegExp(`secret|person-|203\\.0|${buyer.cookie.split('=')[1]}`));
});

test('an address of a step opens the checkout when it is typed or reloaded', async () => {
  const shopper = setup().browser();
  await add(shopper);
  for (const step of ['order', 'again', 'total', 'confirm', 'cancel']) assert.match((await shopper.open(`/checkout/${step}?lang=en`)).html, /name="connectionRef"/);
  assert.equal((await shopper.open('/checkout/other?lang=en')).status, 404);
  assert.match((await shopper.open('/checkout/total?lang=en')).html, /href="\/checkout\?lang=ar"/); // the language switch leads to the page itself
});
