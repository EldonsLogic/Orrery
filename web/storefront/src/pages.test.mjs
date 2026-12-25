import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ReadableStream } from 'node:stream/web';
import { test } from 'node:test';
import { createFakes } from './fakes.mjs';
import { createHandler } from './http.mjs';
import { LIMITS } from './limits.mjs';
import { createPages } from './pages.mjs';

const stores = JSON.parse(readFileSync(new URL('../fixtures/stores.json', import.meta.url), 'utf8'));
const TRADING = 'demo-trading.localhost';
const GIFTS = 'demo-gifts.localhost';
const with1 = (change) => ({ ...stores, 'demo-trading': { ...stores['demo-trading'], ...change } });

function setup({ table = stores, ...options } = {}) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const { botCheck, ...ports } = createFakes({ stores: table, stockOnHand: 1000, now });
  const handle = createHandler({ stores: table, ports, botCheck, mode: 'local', now, ...options });
  const page = createPages({ handle, stores: table });

  // One browser without scripts: keeps its cookie, sends forms as a browser does and follows a redirect.
  function browser(host = TRADING, address = '203.0.113.7') {
    const self = { cookie: '' };
    self.send = async (method, path, body, headers = {}) => {
      const response = await page(new Request(`http://${host}${path}`, {
        method, body, duplex: 'half',
        headers: { ...(self.cookie && { cookie: self.cookie }), ...(method === 'POST' && { origin: `http://${host}`, 'content-type': 'application/x-www-form-urlencoded' }), ...headers },
      }), { address });
      const set = response.headers.get('set-cookie');
      if (set) self.cookie = set.split(';')[0];
      return { status: response.status, headers: response.headers, html: await response.text() };
    };
    self.open = (path, headers) => self.send('GET', path, undefined, headers);
    self.post = async (path, fields, headers) => {
      const answer = await self.send('POST', path, new URLSearchParams(fields).toString(), headers);
      return answer.status === 303 ? { ...(await self.open(answer.headers.get('location'))), from: answer } : answer;
    };
    return self;
  }
  return { browser, clock, page, handle };
}
const add = (shopper, itemRef = 'ITEM-A', quantity = 1, lang = 'en') => shopper.post(`/cart?lang=${lang}`, { itemRef, quantity });
/** What a person reads: no markup, no hidden parts of the head. */
const words = (html) => html.replace(/<head>[\s\S]*<\/head>/, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
const heading = (html) => /<h1[^>]*>([\s\S]*?)<\/h1>/.exec(html)?.[1].replace(/<[^>]+>/g, '');

test('a visitor without scripts goes from the catalogue over a product to the cart, in either language', async () => {
  for (const [lang, dir, product, price, about] of [['ar', 'rtl', 'قهوة محمصة', '250.00 ج.م للقطعة', 'حبوب محمصة'], ['en', 'ltr', 'Roasted coffee', 'EGP 250.00 per piece', 'Roasted beans']]) {
    const shopper = setup().browser();
    const q = lang === 'ar' ? '' : '?lang=en';
    const list = await shopper.open(`/${q}`);
    assert.equal(list.status, 200);
    assert.match(list.html, new RegExp(`^<!doctype html>\\s*<html lang="${lang}" dir="${dir}"`));
    assert.ok(list.html.includes(`href="/product/ITEM-A${q}"`));
    const item = await shopper.open(`/product/ITEM-A${q}`);
    assert.equal(heading(item.html), product);
    assert.ok(words(item.html).includes(price) && words(item.html).includes(about), words(item.html));
    const cart = await add(shopper, 'ITEM-A', 3, lang);
    assert.equal(cart.from.headers.get('location'), `/cart${q}`);
    assert.match(cart.from.headers.get('set-cookie'), /^__Host-cart=[0-9a-f-]{36}; Path=\/; Secure; HttpOnly; SameSite=Lax$/);
    assert.ok(words(cart.html).includes(product));
    assert.match(cart.html, /name="quantity"[^>]*value="3"/);
    assert.match(words((await shopper.open(`/${q}`)).html), /\(3\)/); // the header counts the units
  }
});

test('Arabic is the default, and every link and form of a page keeps the language', async () => {
  const shopper = setup().browser();
  await add(shopper);
  for (const path of ['/', '/product/ITEM-A', '/cart', '/nothing']) {
    for (const query of ['', '?lang=fr', '?lang=ar']) assert.match((await shopper.open(path + query)).html, /<html lang="ar" dir="rtl"/);
    const { html } = await shopper.open(`${path}?lang=en`);
    const targets = [...html.matchAll(/<(?:a|form)[^>]*(?:href|action)="([^"]+)"/g)].map((m) => m[1]).filter((to) => !to.startsWith('#'));
    assert.ok(targets.length >= 3, path);
    const [other, ...same] = [...targets.filter((to) => !to.includes('lang=en')), ...targets.filter((to) => to.includes('lang=en'))];
    assert.equal(other, path === '/nothing' ? '/nothing?lang=ar' : `${path}?lang=ar`); // only the language switch leaves it
    assert.ok(same.every((to) => to.endsWith('?lang=en')), String(same));
  }
});

test('one line can be changed and removed; an empty cart says what to do next', async () => {
  const shopper = setup().browser();
  assert.match(words((await shopper.open('/cart?lang=en')).html), /Your cart is empty/);
  await add(shopper);
  await add(shopper, 'ITEM-B', 2);
  const changed = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-B', quantity: '٥' }); // an Arabic keyboard
  assert.match(changed.html, /value="5"/);
  await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-B', quantity: 0 });
  const last = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 0 });
  assert.equal(last.status, 200);
  assert.match(words(last.html), /Your cart is empty/);
  assert.match(last.html, /href="\/\?lang=en"/);
});

test('a product that is in the cart shows how many, and the form changes that number', async () => {
  const shopper = setup().browser();
  assert.match((await shopper.open('/product/ITEM-A?lang=en')).html, /value="1"/);
  await add(shopper, 'ITEM-A', 4);
  assert.match(words((await add(shopper, 'ITEM-A', 'two')).html), /or 0 to remove the item/);
  const { html } = await shopper.open('/product/ITEM-A?lang=en');
  assert.match(html, /value="4"/);
  assert.match(words(html), /In your cart: 4/);
  assert.match((await add(shopper, 'ITEM-A', 2)).html, /value="2"/);
});

test('a refused quantity stays on the page, named at its field, with what the person typed', async () => {
  const shopper = setup().browser();
  const fresh = await add(shopper, 'ITEM-A', 21);
  assert.equal(fresh.status, 409);
  assert.equal(heading(fresh.html), 'Roasted coffee');
  await add(shopper, 'ITEM-B', 2);
  for (const [quantity, status, text] of [['21', 409, /limits how many units/], ['1.5', 400, /Enter a whole number/], ['two', 400, /Enter a whole number/], ['', 400, /Enter a whole number/], ['-1', 400, /Enter a whole number/], ['<b>"', 400, /Enter a whole number/]]) {
    const { status: got, html } = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-B', quantity });
    assert.equal(got, status, quantity);
    assert.equal(heading(html), 'Your cart');
    const field = /<input[^>]*aria-invalid="true"[^>]*>/.exec(html)[0];
    assert.ok(field.includes(`value="${quantity.replace('<b>"', '&lt;b&gt;&quot;')}"`), field);
    const described = /aria-describedby="([^"]+)"/.exec(field)[1];
    assert.match(new RegExp(`id="${described}"[^>]*>([\\s\\S]*?)</p>`).exec(html)[1], text);
    assert.match(html, /<title>Problem: /);
  }
  assert.match((await shopper.open('/cart?lang=en')).html, /value="2"/); // nothing changed
});

test('the plain error pages: what happened, and one way on', async () => {
  const { browser, clock } = setup();
  const shopper = browser();
  await add(shopper);
  clock.t += 2 * 60 * 60 * 1000;
  for (const answer of [await shopper.open('/cart?lang=en'), await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 2 })]) {
    assert.deepEqual([answer.status, heading(answer.html)], [404, 'Your cart has expired']);
    assert.match(answer.html, /<main[\s\S]*href="\/\?lang=en"/);
  }
  assert.equal((await shopper.open('/?lang=en')).status, 200); // the store itself goes on
  assert.equal((await add(shopper)).status, 200); // and a new cart starts
  for (const [path, title] of [['/nothing', 'Page not found'], ['/product/ITEM-X', 'This item is not sold here'], ['/product/%E0%A4%A', 'Page not found'], ['/product/__proto__', 'This item is not sold here']]) {
    const { status, html } = await shopper.open(`${path}?lang=en`);
    assert.deepEqual([status, heading(html)], [404, title], path);
  }
  const nowhere = await browser('nope.test').open('/?lang=en');
  assert.deepEqual([nowhere.status, heading(nowhere.html)], [404, 'There is no store here']);
  assert.doesNotMatch(nowhere.html, /href="\/(cart)?\?lang=en"|data-tenant/); // nothing here to go to
  const closed = await setup({ mode: 'production' }).browser().open('/?lang=en'); // made-up ports outside local mode
  assert.deepEqual([closed.status, heading(closed.html)], [503, 'The store is not available']);
  const odd = await shopper.send('PATCH', '/cart?lang=en');
  assert.deepEqual([odd.status, odd.headers.get('allow')], [405, 'GET, HEAD, POST']);
});

test('too many tries: a page that says how to go on, and the surface\'s own limits hold for pages and forms', async () => {
  const { browser } = setup();
  const shopper = browser();
  let last;
  for (let i = 0; i <= LIMITS.act.visitor; i += 1) last = await shopper.send('POST', '/cart?lang=en', 'itemRef=ITEM-A&quantity=1');
  assert.deepEqual([last.status, heading(last.html), last.headers.get('retry-after')], [429, 'Too many tries', '60']);
  assert.match(last.html, /<main[\s\S]*href="\/cart\?lang=en"/);
  assert.equal((await shopper.open('/?lang=en')).status, 200);
  for (let i = 0; i <= LIMITS.read.visitor; i += 1) last = await shopper.open('/?lang=en');
  assert.deepEqual([last.status, heading(last.html)], [429, 'Too many tries']);
  assert.equal((await browser(TRADING, '198.51.100.2').open('/')).status, 200);
});

test('a form from another site changes nothing, and a form can bring no price', async () => {
  const shopper = setup().browser();
  await add(shopper);
  for (const origin of ['http://evil.test', 'null']) {
    const { status, html } = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-A', quantity: 9 }, { origin });
    assert.deepEqual([status, heading(html)], [403, 'That did not work'], origin);
  }
  for (const [body, type] of [['itemRef=ITEM-A&quantity=9&unitPriceMinor=1', 'application/x-www-form-urlencoded'], ['itemRef=ITEM-A&quantity=9&__proto__=1', 'application/x-www-form-urlencoded'], [`itemRef=ITEM-A&quantity=9&x=${'y'.repeat(5000)}`, 'application/x-www-form-urlencoded'], [`itemRef=ITEM-A&quantity=9${'&'.repeat(5000)}`, 'application/x-www-form-urlencoded'], ['itemRef=ITEM-A&quantity=9', 'text/plain'], [undefined, 'application/x-www-form-urlencoded']]) {
    const { status } = await shopper.send('POST', '/cart?lang=en', body, { 'content-type': type });
    assert.ok([400, 404].includes(status), `${body?.slice(0, 40)} ${type} ${status}`);
  }
  assert.match((await shopper.open('/cart?lang=en')).html, /value="1"/);
});

test('a form that never ends is given up on, and its place is free again', async () => {
  const { page, browser } = setup({ waitMs: 20, limits: { ...LIMITS, open: { visitor: 1, store: 6, total: 13 } } });
  const body = new ReadableStream({ start: (c) => c.enqueue(new Uint8Array([97])) });
  const request = new Request(`http://${TRADING}/cart?lang=en`, { method: 'POST', body, duplex: 'half', headers: { origin: `http://${TRADING}`, 'content-type': 'application/x-www-form-urlencoded' } });
  assert.equal((await page(request, { address: '203.0.113.7' })).status, 503);
  assert.equal((await browser().open('/')).status, 200);
});

test('a form the surface refuses at the door is not read at all', async () => {
  let pulls = 0;
  const body = new ReadableStream({ pull: (c) => { pulls += 1; c.enqueue(new Uint8Array([97])); } }, { highWaterMark: 0 });
  const request = new Request(`http://${TRADING}/cart`, { method: 'POST', body, duplex: 'half', headers: { origin: 'http://evil.test' } });
  assert.equal((await setup().page(request, { address: '203.0.113.7' })).status, 403);
  assert.equal(pulls, 0);
});

test('names from the store table are text on the page, never markup', async () => {
  const evil = { ar: '<script>x</script>', en: '"><img src=x onerror=y>\'&' };
  const items = { 'A&B"<i>': { name: evil, description: evil, unit: 'pcs', unitPriceMinor: 100 } };
  const table = with1({ items, branding: { ...stores['demo-trading'].branding, displayName: evil } });
  const shopper = setup({ table }).browser();
  const ref = encodeURIComponent('A&B"<i>');
  const pages = [await shopper.open('/?lang=en'), await shopper.open(`/product/${ref}?lang=en`), await add(shopper, 'A&B"<i>'), await shopper.open('/'), await shopper.open('/nothing"><script>')];
  for (const { html } of pages) assert.doesNotMatch(html, /<script|<img|<i>|onerror=y>'/);
  assert.equal(pages[1].status, 200);
  assert.ok(pages[2].html.includes('&quot;&gt;&lt;img src=x onerror=y&gt;&#39;&amp;'));
});

test('an item the store stopped selling can still be taken out of a cart', async () => {
  const table = with1({ items: { ...stores['demo-trading'].items } });
  const shopper = setup({ table }).browser();
  await add(shopper);
  await add(shopper, 'ITEM-B', 2);
  delete table['demo-trading'].items['ITEM-B'];
  const { html } = await shopper.open('/cart?lang=en');
  assert.match(words(html), /An item that is no longer sold here/);
  assert.equal(html.match(/<input id="quantity-/g).length, 1); // nothing to change there, only to remove
  const after = await shopper.post('/cart/line?lang=en', { itemRef: 'ITEM-B', quantity: 0 });
  assert.equal(after.status, 200);
  assert.doesNotMatch(words(after.html), /no longer sold/);
});

test('no page links to another site, whatever address it was opened with', async () => {
  const shopper = setup().browser();
  for (const path of ['//evil.test/x', '/\\evil.test', "/a'&quot;b"]) {
    const { status, html } = await shopper.open(path);
    assert.equal(status, 404);
    for (const [, target] of html.matchAll(/(?:href|action)="([^"]*)"/g)) assert.equal(new URL(target.replaceAll('&amp;', '&'), `http://${TRADING}/`).host, TRADING, target);
    assert.ok(!html.includes('&quot;b'), path);
  }
});

test('a cart that cannot be read is a refusal, never a page that says the cart is empty', async () => {
  const shopper = setup({ limits: { ...LIMITS, read: { visitor: 5, store: 100, total: 1000 } } }).browser();
  const cart = await add(shopper, 'ITEM-A', 4);
  assert.match(cart.html, /value="4"/); // two reads: the items and the cart
  assert.match((await shopper.open('/product/ITEM-A?lang=en')).html, /value="4"/);
  assert.equal((await shopper.open('/product/ITEM-A?lang=en')).status, 429); // the items can be read, the cart cannot
});

test('a price the pages cannot write is not shown at all', async () => {
  const { status, html } = await setup({ table: with1({ currency: 'KWD' }) }).browser().open('/?lang=en');
  assert.deepEqual([status, heading(html)], [503, 'The store is not available']); // three decimals: two would be a wrong price
});

test('amounts are written from the whole minor units, with groups and two decimals', async () => {
  for (const [minor, text] of [[5, 'EGP 0.05'], [100, 'EGP 1.00'], [123456789, 'EGP 1,234,567.89']]) {
    const items = { 'ITEM-A': { ...stores['demo-trading'].items['ITEM-A'], unitPriceMinor: minor } };
    assert.ok(words((await setup({ table: with1({ items }) }).browser().open('/?lang=en')).html).includes(text), text);
  }
});

test('after an order is confirmed the cart page says so, and the next item starts a new cart', async () => {
  const { browser, handle } = setup();
  const shopper = browser();
  await add(shopper, 'ITEM-A', 3);
  const send = async (method, path, body) => {
    const headers = { cookie: shopper.cookie, origin: `http://${TRADING}`, 'content-type': 'application/json' };
    const answer = await (await handle(new Request(`http://${TRADING}${path}`, { method, headers, body: body && JSON.stringify(body) }), { address: '203.0.113.7' })).json();
    assert.equal(answer.ok, true, path);
    return answer;
  };
  await send('PUT', '/v1/cart/delivery', { country: 'EG', connectionRef: 'con_bosta1' });
  await send('POST', '/v1/order', { check: 'person-1' });
  await send('POST', '/v1/order/cash', { quoteId: (await send('POST', '/v1/order/cash-quote')).quoteId });
  const { html } = await shopper.open('/cart?lang=en');
  assert.match(words(html), /already confirmed with cash on delivery/);
  assert.doesNotMatch(html, /<form|Cart \(/);
  assert.match((await shopper.open('/product/ITEM-A?lang=en')).html, /value="1"[\s\S]*Add to cart/);
  const old = shopper.cookie;
  assert.match((await add(shopper, 'ITEM-B')).html, /value="1"/);
  assert.notEqual(shopper.cookie, old);
});

test('a cart with an order cannot be changed from the page', async () => {
  const { browser, handle } = setup();
  const shopper = browser(GIFTS);
  await add(shopper);
  const order = new Request(`http://${GIFTS}/v1/order`, { method: 'POST', body: '{"check":"person-1"}', headers: { cookie: shopper.cookie, origin: `http://${GIFTS}`, 'content-type': 'application/json' } });
  assert.equal((await handle(order, { address: '203.0.113.7' })).status, 200);
  const { html } = await shopper.open('/cart?lang=en');
  assert.doesNotMatch(html, /<form/);
  assert.match(words(html), /order is already being placed/);
  const refused = await add(shopper, 'ITEM-A', 2);
  assert.equal(refused.status, 409);
  assert.match(words(refused.html), /order is already being placed/);
});

test('the pages show the service\'s figures only: no sum of their own, no way to pay online', async () => {
  const { browser } = setup();
  const shopper = browser();
  await add(shopper, 'ITEM-A', 3);
  for (const lang of ['ar', 'en']) {
    const seen = [];
    for (const path of ['/', '/product/ITEM-A', '/cart']) seen.push(words((await shopper.open(`${path}?lang=${lang}`)).html));
    const amounts = new Set(seen.flatMap((text) => text.match(/\d[\d,]*\.\d+/g)));
    const published = Object.values(stores['demo-trading'].items).map((i) => (i.unitPriceMinor / 100).toFixed(2));
    for (const amount of amounts) assert.ok(published.includes(amount.replaceAll(',', '')), amount); // 750.00 would be ours
    assert.doesNotMatch(seen.join(' '), /online|card|tax|VAT|invoice|إلكتروني|بطاقة|ضريبة|فاتورة/i);
  }
});

test('the surface itself is still there, unchanged, beside the pages', async () => {
  const { page } = setup();
  const response = await page(new Request(`http://${TRADING}/v1/catalogue?lang=en`), { address: '203.0.113.7' });
  assert.equal(response.headers.get('content-type'), 'application/json; charset=utf-8');
  assert.equal((await response.json()).items[0].name, 'Roasted coffee');
});

test('a page may load only its own styles and fonts, runs no script and tells no other site its address', async () => {
  const shopper = setup().browser();
  for (const path of ['/', '/cart', '/nothing']) {
    const { headers, html } = await shopper.open(path);
    assert.equal(headers.get('content-security-policy'), "default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'");
    assert.equal(headers.get('content-type'), 'text/html; charset=utf-8');
    assert.equal(headers.get('referrer-policy'), 'same-origin'); // no-referrer would make a browser send forms with Origin: null
    assert.equal(headers.get('x-content-type-options'), 'nosniff');
    assert.equal(headers.get('cache-control'), 'no-store');
    assert.doesNotMatch(html, /<script|style="|https?:\/\//);
  }
  const head = await shopper.send('HEAD', '/');
  assert.deepEqual([head.status, head.html], [200, '']);
});
