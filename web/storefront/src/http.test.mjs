import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { request as httpRequest } from 'node:http';
import { ReadableStream } from 'node:stream/web';
import { test } from 'node:test';
import { setImmediate as turn } from 'node:timers/promises';
import { URL } from 'node:url';
import { createFakes } from './fakes.mjs';
import { createHandler, takesCash } from './http.mjs';
import { LIMITS } from './limits.mjs';
import { modeOf, serve } from './server.mjs';

const stores = JSON.parse(readFileSync(new URL('../fixtures/stores.json', import.meta.url), 'utf8'));
const TRADING = 'demo-trading.localhost';
const GIFTS = 'demo-gifts.localhost';
const BOSTA = { country: 'EG', connectionRef: 'con_bosta1' };
const ITEM = { itemRef: 'ITEM-A', quantity: 1 };
const never = () => new Promise(() => {});

function setup({ ports, table = stores, checked = true, ...options } = {}) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const { botCheck, ...fakes } = createFakes({ stores: table, stockOnHand: 1000, now });
  const log = [];
  const handle = createHandler({ stores: table, ports: { ...fakes, ...ports }, botCheck: checked ? botCheck : undefined, mode: 'local', now, log: (entry) => log.push(entry), ...options });

  // One browser: keeps its cookie and names its page, as a browser does.
  function browser(host = TRADING, address = '203.0.113.7') {
    const self = { cookie: '' };
    self.send = async (method, path, body, headers = {}) => {
      const request = new Request(`http://${host}${path}`, {
        method,
        headers: { ...(method === 'GET' ? {} : { origin: `http://${host}` }), ...(body === undefined ? {} : { 'content-type': 'application/json' }), ...(self.cookie ? { cookie: self.cookie } : {}), ...headers },
        body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
      });
      const response = await handle(request, { address });
      const set = response.headers.get('set-cookie');
      if (set) self.cookie = set.split(';')[0];
      return { status: response.status, headers: response.headers, body: await response.json() };
    };
    // Up to a held order, delivery chosen. `check` is a token the made-up bot check accepts once.
    self.order = async (check = 'person-1') => {
      await self.send('POST', '/v1/cart', { itemRef: 'ITEM-A', quantity: 2 });
      if (host === TRADING) await self.send('PUT', '/v1/cart/delivery', BOSTA);
      return self.send('POST', '/v1/order', { check });
    };
    return self;
  }
  return { browser, clock, fakes, log, handle };
}

test('a visitor goes from the catalogue to a placed cash on delivery order over HTTP', async () => {
  const { botCheck, ...ports } = createFakes({ stores });
  const server = await serve(createHandler({ stores, ports, botCheck, mode: 'local' }));
  const { port, address } = server.address();
  assert.equal(address, '127.0.0.1');
  let cookie = '';
  const send = (method, path, body, host = `${TRADING}:${port}`) => new Promise((resolve, reject) => {
    const headers = { host, cookie, ...(method === 'GET' ? {} : { origin: `http://${host}`, 'content-type': 'application/json' }) };
    const call = httpRequest({ host: '127.0.0.1', port, method, path, headers }, async (res) => {
      if (res.headers['set-cookie']) cookie = res.headers['set-cookie'][0].split(';')[0];
      const text = await res.setEncoding('utf8').reduce((all, part) => all + part, '');
      resolve({ status: res.statusCode, body: JSON.parse(text) });
    });
    call.on('error', reject);
    call.end(body && JSON.stringify(body));
  });
  try {
    const { items } = (await send('GET', '/v1/catalogue?lang=en')).body;
    assert.equal(items[0].name, 'Roasted coffee');
    assert.equal((await send('POST', '/v1/cart', { itemRef: items[0].itemRef, quantity: 1 })).body.state, 'open');
    await send('PUT', '/v1/cart/lines', { itemRef: items[0].itemRef, quantity: 2 });
    const { options } = (await send('GET', '/v1/delivery-options?country=EG&lang=en')).body;
    assert.deepEqual(options[0], { connectionRef: 'con_bosta1', cashOnDelivery: true, courier: 'Bosta' });
    await send('PUT', '/v1/cart/delivery', { country: 'EG', connectionRef: options[0].connectionRef });
    const placed = (await send('POST', '/v1/order', { check: 'person-1' })).body;
    assert.equal(placed.ok, true);
    const quote = (await send('POST', '/v1/order/cash-quote')).body;
    assert.deepEqual(quote.amountDue, { minor: 50000, currency: 'EGP' });
    const confirmed = await send('POST', '/v1/order/cash', { quoteId: quote.quoteId });
    assert.equal(confirmed.status, 200);
    assert.equal(confirmed.body.orderId, placed.orderId);
    const cart = (await send('GET', '/v1/cart')).body;
    assert.equal(cart.state, 'cash_confirmed');
    assert.deepEqual(cart.order.amountDue, quote.amountDue);
    // The transport: a body that is too big, and a host or an address that brings more than it should.
    assert.equal((await send('GET', '/nothing', undefined, `${TRADING}/v1/catalogue?`)).status, 400);
    assert.equal((await send('PUT', '/v1/cart/lines', { itemRef: 'x'.repeat(5000) })).status, 400);
    for (const path of ['//evil.test/v1/catalogue', 'http://demo-gifts.localhost/v1/catalogue']) assert.equal((await send('GET', path)).status, 400);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test('the transport tells the visitor\'s address as it sees it, not as the visitor names it', async () => {
  const server = await serve(async (request, { address }) => new Response(address));
  const headers = { 'x-forwarded-for': '203.0.113.7', forwarded: 'for=203.0.113.7' };
  const seen = await new Promise((resolve, reject) => {
    httpRequest({ host: '127.0.0.1', port: server.address().port, headers }, (res) => { res.setEncoding('utf8').once('data', resolve); }).on('error', reject).end();
  });
  server.closeAllConnections();
  server.close();
  assert.equal(seen, '127.0.0.1');
});

test('the store comes from the host name and from nothing else', async () => {
  const { browser, fakes, log } = setup();
  const names = async (host, path = '/v1/catalogue', headers) => (await browser(host).send('GET', path, undefined, headers)).body.items?.length;
  assert.equal(await names(TRADING), 2);
  assert.equal(await names(GIFTS), 1);
  assert.equal(await names('DEMO-GIFTS.localhost:8787'), 1);
  const wish = { 'x-forwarded-host': GIFTS, 'x-tenant-id': 't_demo_gifts', forwarded: `host=${GIFTS}`, 'x-store': 'demo-gifts' };
  assert.equal(await names(TRADING, '/v1/catalogue?store=demo-gifts&tenant=t_demo_gifts&host=demo-gifts.localhost', wish), 2);
  for (const host of ['localhost', 'demo-trading', 'x.demo-trading.localhost', 'demo-trading.localhost.evil.test', '127.0.0.1', '__proto__', 'constructor']) {
    const { status, body } = await browser(host).send('GET', '/v1/catalogue');
    assert.deepEqual([status, body.code], [404, 'store_not_found'], host);
  }
  const shopper = browser(TRADING);
  await shopper.order();
  assert.equal(fakes.calls.stock[0].context.tenantId, 't_demo_trading');
  assert.equal(log.at(-1).store, 'demo-trading');
});

test('a host name that two stores claim, or that is not a plain name, stops the service at the start', () => {
  const with2 = (hosts) => ({ ...stores, 'demo-gifts': { ...stores['demo-gifts'], hosts } });
  for (const hosts of [[TRADING], ['Demo.localhost'], ['*.localhost'], ['a.localhost:80'], ['']]) {
    assert.throws(() => setup({ table: with2(hosts) }), /host/, String(hosts));
  }
  assert.doesNotThrow(() => setup({ table: with2([]) }));
});

test('a body may hold only the fields of its route: no price, total, store or tenant', async () => {
  const { browser, fakes } = setup();
  const shopper = browser();
  await shopper.order();
  await shopper.send('DELETE', '/v1/order');
  const wrong = [
    ['PUT', '/v1/cart/lines', { itemRef: 'ITEM-A', quantity: 1, unitPriceMinor: 1 }],
    ['PUT', '/v1/cart/lines', { itemRef: 'ITEM-A', quantity: 1, tenantId: 't_demo_gifts' }],
    ['PUT', '/v1/cart/lines', '{"itemRef":"ITEM-A","quantity":1,"__proto__":{"a":1}}'],
    ['PUT', '/v1/cart/delivery', { ...BOSTA, store: 'demo-gifts' }],
    ['POST', '/v1/order', { check: 'person-2', amountDue: { minor: 1, currency: 'EGP' } }],
    ['POST', '/v1/order/cash', { quoteId: 'x', amountDue: { minor: 1, currency: 'EGP' } }],
    ['POST', '/v1/order/payment', { amount: 1 }],
    ['POST', '/v1/order/cash-quote', { orderId: 'x', cartId: 'x' }], ['DELETE', '/v1/order', { orderId: 'x', store: 'demo-gifts' }],
    ['PUT', '/v1/cart/lines', '[]'], ['PUT', '/v1/cart/lines', 'null'], ['PUT', '/v1/cart/lines', '{'],
    ['PUT', '/v1/cart/lines', { itemRef: 'x'.repeat(5000), quantity: 1 }],
  ];
  const before = fakes.calls.stock.length;
  for (const [method, path, body] of wrong) {
    const answer = await shopper.send(method, path, body);
    assert.deepEqual([answer.status, answer.body.code], [400, 'invalid_request'], `${path} ${JSON.stringify(body).slice(0, 60)}`);
  }
  assert.equal((await shopper.send('PUT', '/v1/cart/lines', '{"itemRef":"ITEM-A","quantity":1}', { 'content-type': 'text/plain' })).status, 400);
  assert.equal(fakes.calls.stock.length, before);
});

test('the total comes from the books side, whatever the shopper sends', async () => {
  const figures = { forOrder: async () => ({ minor: 57123, currency: 'EGP' }) };
  const { browser, fakes } = setup({ ports: { figures } });
  const shopper = browser();
  await shopper.order();
  const quote = (await shopper.send('POST', '/v1/order/cash-quote')).body;
  assert.equal((await shopper.send('POST', '/v1/order/cash', { quoteId: 'guess' })).body.code, 'quote_needed');
  assert.deepEqual((await shopper.send('POST', '/v1/order/cash', { quoteId: quote.quoteId })).body.amountDue, { minor: 57123, currency: 'EGP' });
  const other = browser(TRADING, '198.51.100.2');
  await other.order('person-2');
  assert.equal((await other.send('POST', '/v1/order/payment')).body.redirectUrl, 'https://pay.example.com/session/fake1');
  assert.deepEqual(fakes.calls.payments[0].request.amount, { minor: 57123, currency: 'EGP' });
});

test('another visitor cannot read, change, confirm or cancel a cart or an order', async () => {
  const { browser, fakes } = setup();
  const owner = browser();
  const { orderId } = (await owner.order()).body;
  const cartId = owner.cookie.split('=')[1];
  assert.match(cartId, /^[0-9a-f-]{36}$/);
  const everything = [
    ['GET', '/v1/cart'], ['PUT', '/v1/cart/lines', { itemRef: 'ITEM-A', quantity: 1 }], ['PUT', '/v1/cart/delivery', BOSTA], ['POST', '/v1/order', { check: 'person-2' }],
    ['DELETE', '/v1/order'], ['POST', '/v1/order/payment'], ['POST', '/v1/order/cash-quote'], ['POST', '/v1/order/cash', { quoteId: 'x' }],
  ];
  let stranger;
  // no cookie, the order id, a guess, two carts at once, and the right cart at another store
  for (const cookie of ['', `__Host-cart=${orderId}`, `cart=${cartId}`, '__Host-cart=1', `__Host-cart=${cartId}x`, `__Host-cart=${cartId}; __Host-cart=${orderId}`]) {
    stranger = browser(TRADING, `198.51.100.${cookie.length}`); // a new one each time, so no limit answers first
    for (const [method, path, body] of everything) {
      stranger.cookie = cookie;
      const answer = await stranger.send(method, path, body);
      assert.deepEqual([answer.status, answer.body.code], [404, 'cart_not_found'], `${cookie} ${path}`);
    }
  }
  const elsewhere = browser(GIFTS, '198.51.100.3');
  elsewhere.cookie = owner.cookie;
  for (const [method, path, body] of everything) assert.equal((await elsewhere.send(method, path, body)).body.code, 'cart_not_found', path);
  assert.equal((await stranger.send('GET', `/v1/order/${orderId}`)).status, 404);
  assert.equal((await stranger.send('GET', `/v1/cart?cartId=${cartId}`, undefined, { cookie: '' })).status, 404);
  assert.equal(fakes.calls.stock.length, 1);
  assert.equal((await owner.send('GET', '/v1/cart')).body.state, 'held');
});

test('the cart id is only in a cookie that scripts and other sites cannot use', async () => {
  const { browser, log } = setup();
  const shopper = browser();
  const made = await shopper.send('POST', '/v1/cart', ITEM);
  const cookie = made.headers.get('set-cookie');
  const cartId = shopper.cookie.split('=')[1];
  assert.equal(cookie, `__Host-cart=${cartId}; Path=/; Secure; HttpOnly; SameSite=Lax`);
  assert.equal(JSON.stringify(made.body).includes(cartId), false);
  assert.equal(JSON.stringify((await shopper.send('GET', '/v1/cart')).body).includes(cartId), false);
  const again = await shopper.send('POST', '/v1/cart', { itemRef: 'ITEM-B', quantity: 2 }); // the same browser keeps its cart
  assert.equal(again.headers.get('set-cookie'), null);
  assert.deepEqual(again.body.lines, [ITEM, { itemRef: 'ITEM-B', quantity: 2 }]);
  const text = JSON.stringify(log);
  for (const secret of [cartId, '203.0.113.7']) assert.equal(text.includes(secret), false);
});

test('a change is taken only from the store\'s own page', async () => {
  const { browser } = setup();
  const shopper = browser();
  await shopper.order();
  for (const origin of ['http://evil.test', `http://${GIFTS}`, `https://${TRADING}`, `http://${TRADING}:81`, 'null', '']) {
    for (const [method, path] of [['DELETE', '/v1/order'], ['POST', '/v1/order/payment'], ['POST', '/v1/cart']]) {
      const { status, body } = await shopper.send(method, path, undefined, { origin });
      assert.deepEqual([status, body.code], [403, 'origin_refused'], `${origin} ${path}`);
    }
  }
  assert.equal((await shopper.send('GET', '/v1/cart')).body.state, 'held');
  for (const method of ['GET', 'PATCH', 'toString']) assert.equal((await shopper.send(method, '/v1/order')).status, 405, method); // a link can never place or cancel anything
});

test('the same checkout sent again and again books one order', async () => {
  const { browser, fakes } = setup();
  const shopper = browser();
  const first = (await shopper.order()).body;
  const replays = await Promise.all([1, 2, 3].map(() => shopper.send('POST', '/v1/order', { check: 'person-1' })));
  for (const { body } of replays) assert.equal(body.orderId, first.orderId);
  const { quoteId } = (await shopper.send('POST', '/v1/order/cash-quote')).body;
  const confirm = () => shopper.send('POST', '/v1/order/cash', { quoteId });
  const answers = [...await Promise.all([confirm(), confirm()]), await confirm()];
  for (const { body } of answers) assert.deepEqual([body.ok, body.orderId], [true, first.orderId]);
  assert.equal((await shopper.send('POST', '/v1/order', { check: 'person-2' })).body.code, 'cod_confirmed');
  assert.equal((await shopper.send('POST', '/v1/order/payment')).body.code, 'cod_confirmed');
  assert.equal(fakes.calls.stock.filter((c) => c.operation === 'reserve_stock').length, 1);
  assert.equal(fakes.calls.payments.length, 0);
  // A new order starts with a new cart, and an old confirmation cannot book it.
  await shopper.send('POST', '/v1/cart', ITEM);
  assert.equal((await shopper.send('GET', '/v1/cart')).body.state, 'open');
  assert.equal((await confirm()).body.code, 'order_not_placed');
});

test('two clicks at once, with a check that passes once, make one order', async () => {
  const { browser, fakes } = setup();
  const shopper = browser();
  await shopper.send('POST', '/v1/cart', ITEM);
  await shopper.send('PUT', '/v1/cart/delivery', BOSTA);
  const both = await Promise.all([1, 2].map(() => shopper.send('POST', '/v1/order', { check: 'person-1' })));
  assert.deepEqual(both.map((r) => r.body.code), [undefined, 'check_needed']);
  assert.equal((await shopper.send('GET', '/v1/cart')).body.order.orderId, both[0].body.orderId);
  assert.equal(fakes.calls.stock.length, 1);
});

test('a cancelled order gives the stock back; the next order needs a new check', async () => {
  const { browser, fakes } = setup();
  const shopper = browser();
  await shopper.order();
  assert.equal((await shopper.send('DELETE', '/v1/order')).body.ok, true);
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
  assert.equal((await shopper.send('POST', '/v1/order', { check: 'person-1' })).body.code, 'check_needed');
  assert.equal((await shopper.send('POST', '/v1/order', { check: 'person-2' })).body.ok, true);
});

test('a cancellation during the bot check is not answered as done while the order goes on', async () => {
  let pass;
  const botCheck = { verify: () => new Promise((resolve) => { pass = () => resolve({ human: true }); }) };
  const { browser, fakes } = setup({ botCheck });
  const shopper = browser();
  const placing = shopper.order('x');
  for (let i = 0; i < 100 && !pass; i += 1) await turn();
  const cancel = await shopper.send('DELETE', '/v1/order');
  assert.deepEqual([cancel.status, cancel.body.code], [503, 'order_pending']);
  assert.equal(fakes.calls.stock.length, 0);
  pass();
  assert.equal((await placing).body.ok, true);
  assert.equal((await shopper.send('DELETE', '/v1/order')).body.ok, true);
  assert.equal(fakes.held.get('t_demo_trading/ITEM-A'), 0);
});

test('no stock is held before the bot check says it is a person', async () => {
  const failing = { verify: async () => { throw new Error('down'); } };
  for (const [botCheck, check, code] of [
    [undefined, 'made-up', 'check_needed'], [undefined, undefined, 'check_needed'], [undefined, 7, 'check_needed'],
    [{ verify: async () => ({ human: 'yes' }) }, 'x', 'check_needed'], [{ verify: async () => true }, 'x', 'check_needed'], [{ verify: async () => null }, 'x', 'check_needed'],
    [failing, 'x', 'check_unavailable'], [{ verify: never }, 'x', 'check_unavailable'],
  ]) {
    const { browser, fakes } = setup({ waitMs: 20, ...(botCheck && { botCheck }) });
    const { status, body } = await browser().order(check === undefined ? null : check);
    assert.deepEqual([status, body.code], [code === 'check_needed' ? 403 : 503, code]);
    assert.equal(fakes.calls.stock.length, 0);
  }
  const asked = [];
  const { browser } = setup({ botCheck: { verify: async (question) => { asked.push(question); return { human: true }; } } });
  for (const none of [null, '', 7, {}]) assert.equal((await browser().order(none)).body.code, 'check_needed'); // not even asked
  await browser().order('token');
  assert.deepEqual(asked, [{ store: 'demo-trading', action: 'place_order', token: 'token' }]); // and no address
});

// The same ports without the mark of a made-up one, as if they were real.
function unmarked() {
  const fakes = createFakes({ stores });
  const ports = Object.fromEntries(['stock', 'figures', 'payments', 'shipping'].map((name) => [name, { ...fakes[name], synthetic: undefined }]));
  return { fakes, ports, botCheck: { verify: async ({ token }) => ({ human: token === 'person' }) } };
}
const NOT_LOCAL = ['production', undefined, 'LOCAL', 'test', true];
// The one kind of store whose orders can be finished outside local mode: Egypt, an e-receipt issuer named, cash taken.
const withStore = (more) => ({ ...stores, 'demo-trading': { ...stores['demo-trading'], eReceiptIssuer: 'someone', ...more } });

test('outside local mode one made-up port refuses everything', async () => {
  const { fakes, ports, botCheck } = unmarked();
  for (const mode of NOT_LOCAL) {
    for (const [name, port] of Object.entries(fakes).filter(([, p]) => p.synthetic)) {
      const options = name === 'botCheck' ? { ports, botCheck: port } : { ports: { ...ports, [name]: port }, botCheck };
      const { status, body } = await setup({ mode, ...options }).browser().send('GET', '/v1/catalogue');
      assert.deepEqual([status, body.code], [503, 'unavailable'], name);
    }
    assert.equal((await setup({ mode, ports, botCheck }).browser().send('GET', '/v1/catalogue')).status, 200);
  }
});

test('outside local mode no order starts and no stock is held: there is no way to finish one there', async () => {
  const collect = withStore({ deliveryOptional: true });
  for (const mode of NOT_LOCAL) {
    for (const [host, table] of [[TRADING, stores], [TRADING, withStore()], [TRADING, collect], [GIFTS, stores]]) {
      const { fakes, ports, botCheck } = unmarked();
      for (const checked of [true, false]) {
        const { browser } = setup({ mode, ports, table, checked, ...(checked && { botCheck }) });
        const shopper = browser(host);
        const go = (method, path, body) => shopper.send(method, path, body, { origin: `https://${host}` });
        assert.equal((await go('POST', '/v1/cart', ITEM)).body.ok, true);
        assert.equal((await go('PUT', '/v1/cart/delivery', BOSTA)).body.code, 'receiver_closed');
        const { status, body } = await go('POST', '/v1/order', { check: 'person' });
        assert.deepEqual([status, body.code], [409, 'store_closed'], `${mode} ${host}`);
        const paid = await go('POST', '/v1/order/payment');
        assert.deepEqual([paid.status, paid.body.code], [409, 'payment_closed']); // not "try again shortly"
      }
      assert.deepEqual([fakes.calls.stock.length, fakes.calls.payments.length], [0, 0]);
    }
  }
  assert.equal((await setup({ checked: false }).browser().order(null)).body.ok, true); // this machine only, also without a bot check
});

test('a store takes cash only in Egypt, with an e-receipt issuer and a limit', () => {
  const able = withStore()['demo-trading'];
  assert.equal(takesCash(able), true);
  for (const less of [{ currency: 'QAR' }, { eReceiptIssuer: undefined }, { eReceiptIssuer: '' }, { codMaxMinor: undefined }, { codMaxMinor: 0 }]) assert.equal(takesCash({ ...able, ...less }), false, JSON.stringify(less));
});

test('an order that cannot be placed asks no person check', async () => {
  let asked = 0;
  const botCheck = { verify: async () => { asked += 1; return { human: true }; } };
  const { browser } = setup({ botCheck, table: withStore({ maxOpenHolds: 1 }) });
  const shopper = browser();
  const place = async (who) => (await who.send('POST', '/v1/order', { check: 'x' })).body.code;
  await shopper.send('POST', '/v1/cart', ITEM);
  assert.equal(await place(shopper), 'delivery_not_chosen');
  await shopper.send('PUT', '/v1/cart/lines', { ...ITEM, quantity: 0 });
  assert.equal(await place(shopper), 'cart_empty');
  assert.equal(asked, 0);
  await shopper.send('PUT', '/v1/cart/lines', ITEM);
  await shopper.send('PUT', '/v1/cart/delivery', BOSTA);
  assert.equal(await place(shopper), undefined);
  const second = browser();
  await second.send('POST', '/v1/cart', ITEM);
  await second.send('PUT', '/v1/cart/delivery', BOSTA);
  assert.equal(await place(second), 'visitor_limit');
  assert.equal(asked, 1);
});

test('the server is local only when it is told so', async () => {
  for (const env of [{}, { NODE_ENV: 'development' }, { STOREFRONT_MODE: '' }, { STOREFRONT_MODE: 'LOCAL' }, { STOREFRONT_MODE: 'production' }]) {
    const { status } = await setup({ mode: modeOf(env) }).browser().send('GET', '/v1/catalogue');
    assert.equal(status, 503, JSON.stringify(env));
  }
  assert.equal((await setup({ mode: modeOf({ STOREFRONT_MODE: 'local', NODE_ENV: 'production' }) }).browser().send('GET', '/v1/catalogue')).status, 200);
});

test('outside local mode no delivery and no cash order, because nobody is asked who receives it', async () => {
  const { fakes, ports, botCheck } = unmarked();
  const table = { ...stores, 'demo-trading': { ...stores['demo-trading'], eReceiptIssuer: 'someone', deliveryOptional: true } };
  for (const mode of NOT_LOCAL) {
    const shopper = setup({ mode, ports, botCheck, table }).browser();
    const go = (method, path, body) => shopper.send(method, path, body, { origin: `https://${TRADING}` });
    assert.equal((await go('POST', '/v1/cart', ITEM)).body.noDelivery, 'receiver_closed', String(mode));
    for (const [method, path, body] of [
      ['GET', '/v1/delivery-options?country=EG'], ['PUT', '/v1/cart/delivery', BOSTA], ['POST', '/v1/order/cash-quote'], ['POST', '/v1/order/cash', { quoteId: 'x' }],
    ]) {
      const refused = await go(method, path, body);
      assert.deepEqual([refused.status, refused.body.code], [409, 'receiver_closed'], `${mode} ${path}`);
      assert.match(refused.body.message, /اسمك وهاتفك وعنوانك/);
    }
    assert.equal((await go('GET', '/v1/cart')).body.state, 'open');
  }
  assert.equal(fakes.calls.figures.length + fakes.calls.shipping.length, 0);
  const local = setup().browser();
  assert.equal((await local.send('POST', '/v1/cart', ITEM)).body.noDelivery, null);
  assert.equal((await setup().browser(GIFTS).send('POST', '/v1/cart', ITEM)).body.noDelivery, 'delivery_not_offered');
});

test('one visitor reaches a limit, others and the next minute do not', async () => {
  const { browser, clock } = setup();
  const greedy = browser(TRADING, '2001:db8:1:2::1');
  for (let i = 0; i < LIMITS.act.visitor; i += 1) assert.equal((await greedy.send('POST', '/v1/cart', ITEM)).status, 200);
  const refused = await greedy.send('POST', '/v1/cart', ITEM);
  assert.deepEqual([refused.status, refused.body.code, refused.headers.get('retry-after')], [429, 'too_many_requests', '60']);
  assert.equal((await browser(TRADING, '2001:db8:1:2:ffff::9').send('POST', '/v1/cart', ITEM)).status, 429); // the same network
  assert.equal((await browser(TRADING, '2001:db8:1:3::1').send('POST', '/v1/cart', ITEM)).status, 200);
  assert.equal((await greedy.send('GET', '/v1/catalogue')).status, 200); // reading has a limit of its own
  clock.t += 60 * 1000;
  assert.equal((await greedy.send('POST', '/v1/cart', ITEM)).status, 200);
});

test('a cart is made with its first item and with nothing else', async () => {
  const { browser } = setup();
  const visitor = browser();
  for (const [body, status, code] of [[undefined, 404, 'item_not_found'], [{ itemRef: 'ITEM-X', quantity: 1 }, 404, 'item_not_found'], [{ itemRef: 'ITEM-A', quantity: 0 }, 400, 'invalid_quantity'], [{ ...ITEM, visitor: 'x' }, 400, 'invalid_request']]) {
    const answer = await visitor.send('POST', '/v1/cart', body);
    assert.deepEqual([answer.status, answer.body.code, answer.headers.get('set-cookie')], [status, code, null]);
  }
  assert.equal((await visitor.send('GET', '/v1/cart')).body.code, 'cart_not_found');
  assert.deepEqual((await visitor.send('POST', '/v1/cart', ITEM)).body.lines, [ITEM]);
  await visitor.send('PUT', '/v1/cart/delivery', BOSTA);
  await visitor.send('POST', '/v1/order', { check: 'person-1' });
  assert.equal((await visitor.send('POST', '/v1/cart', ITEM)).body.code, 'cart_locked'); // no way round a placed order
});

test('an item without a name is left out of the catalogue, and the log says which', async () => {
  const items = { ...stores['demo-trading'].items, 'ITEM-A': { ...stores['demo-trading'].items['ITEM-A'], name: { en: 'Roasted coffee' } }, 'ITEM-X': { name: {}, unit: 'pcs', unitPriceMinor: 1 } };
  const { browser, log } = setup({ table: withStore({ items }) });
  const { body } = await browser().send('GET', '/v1/catalogue');
  assert.deepEqual(Object.keys(body), ['ok', 'items']);
  assert.deepEqual(body.items.map(({ itemRef, name, nameLang }) => [itemRef, name, nameLang]), [['ITEM-A', 'Roasted coffee', 'en'], ['ITEM-B', 'كوب خزفي', undefined]]);
  assert.deepEqual(log, [{ event: 'storefront_request', store: 'demo-trading', route: 'GET /v1/catalogue', code: undefined, orderId: undefined, unnamed: { count: 1, items: ['ITEM-X'] }, status: 200 }]);
  await browser(GIFTS).send('GET', '/v1/catalogue');
  assert.equal('unnamed' in log.at(-1), false);
});

test('four addresses that fill a store with carts shut nobody out', async () => {
  const { browser, clock } = setup();
  const early = browser(TRADING, '198.51.100.1');
  await early.send('POST', '/v1/cart', ITEM);
  for (let minute = 0; minute < 9; minute += 1) {
    clock.t += 60 * 1000;
    for (const n of [1, 2, 3, 4]) for (let i = 0; i < LIMITS.act.visitor; i += 1) await browser(TRADING, `203.0.113.${n}`).send('POST', '/v1/cart', ITEM);
  }
  assert.equal((await browser(TRADING, '203.0.113.1').send('POST', '/v1/cart', ITEM)).status, 429);
  const late = browser(TRADING, '198.51.100.2');
  assert.equal((await late.order()).body.ok, true);
  assert.equal((await early.send('GET', '/v1/cart')).body.state, 'open');
});

test('one visitor gets a quarter of a store\'s stock holds, in however many browsers', async () => {
  const table = { ...stores, 'demo-trading': { ...stores['demo-trading'], maxOpenHolds: 4 } };
  const { browser } = setup({ table });
  assert.equal((await browser().order('person-1')).body.ok, true);
  const second = await browser().order('person-2');
  assert.deepEqual([second.status, second.body.code], [429, 'visitor_limit']);
  assert.equal((await browser(TRADING, '198.51.100.2').order('person-3')).body.ok, true);
});

test('a store that uses all it can get never stops another store', async () => {
  const limits = { read: { visitor: 5, store: 30, total: 40 }, act: { visitor: 10, store: 30, total: 40 }, open: LIMITS.open };
  const { browser } = setup({ limits });
  let served = 0;
  let last;
  for (let i = 0; i < 60; i += 1) {
    last = await browser(TRADING, `203.0.113.${i}`).send('GET', '/v1/catalogue');
    if (last.status === 200) served += 1;
  }
  assert.equal(served, 30); // its own quarter of the total, and the half that is shared
  assert.deepEqual([last.status, last.body.code], [503, 'store_busy']);
  for (let i = 0; i < 10; i += 1) assert.equal((await browser(GIFTS, `203.0.113.${i}`).send('GET', '/v1/catalogue')).status, 200, String(i));
  assert.equal((await browser(GIFTS, '203.0.113.99').send('GET', '/v1/catalogue')).status, 503); // 40 in total
});

test('a store whose books side hangs fills its own places only; another store sells on', async () => {
  const fakes = createFakes({ stores, stockOnHand: 1000 });
  let hang = true;
  const call = (request) => (hang && request.context.tenantId === 't_demo_trading' ? never() : fakes.stock.call(request));
  const botCheck = { verify: async () => ({ human: true }) };
  const limits = { ...LIMITS, open: { visitor: 2, store: 6, total: 8 } };
  const table = { ...stores, 'demo-trading': { ...stores['demo-trading'], maxOpenHolds: 100 } };
  const { browser } = setup({ table, ports: { stock: { call } }, botCheck, limits, portMs: 150 });
  const waiting = [];
  const shoppers = Array.from({ length: 7 }, (_, i) => browser(TRADING, `203.0.113.${i}`));
  for (const shopper of shoppers) {
    await shopper.send('POST', '/v1/cart', ITEM);
    await shopper.send('PUT', '/v1/cart/delivery', BOSTA);
  }
  for (const shopper of shoppers.slice(0, 6)) waiting.push(shopper.send('POST', '/v1/order', { check: 'x' }));
  const refused = await shoppers[6].send('POST', '/v1/order', { check: 'x' });
  assert.deepEqual([refused.status, refused.body.code], [503, 'store_busy']);
  const elsewhere = await browser(GIFTS, '203.0.113.1').order('x');
  assert.equal(elsewhere.body.ok, true);
  for (const { status, body } of await Promise.all(waiting)) assert.deepEqual([status, body.code], [503, 'order_pending']);
  hang = false; // the places are free again, and each waiting order goes on under its own key
  assert.equal((await shoppers[0].send('POST', '/v1/order')).body.ok, true);
  assert.equal((await shoppers[6].send('POST', '/v1/order', { check: 'x' })).body.ok, true);
});

test('one visitor cannot hold more than a few places at once', async () => {
  const { browser } = setup({ ports: { shipping: { capabilities: never } }, limits: { ...LIMITS, open: { visitor: 2, store: 6, total: 8 } }, portMs: 50 });
  const greedy = browser();
  const open = [1, 2, 3].map(() => greedy.send('GET', '/v1/delivery-options?country=EG'));
  const someone = await browser(TRADING, '198.51.100.2').send('GET', '/v1/catalogue');
  assert.equal(someone.status, 200);
  assert.deepEqual((await Promise.all(open)).map((r) => r.body.code), ['shipping_unavailable', 'shipping_unavailable', 'too_many_requests']);
});

test('a body that never ends is given up on, and its place is free again', async () => {
  const { handle, browser } = setup({ waitMs: 20, limits: { ...LIMITS, open: { visitor: 1, store: 6, total: 8 } } });
  const body = new ReadableStream({ start: (c) => c.enqueue(new Uint8Array([123])) });
  const request = new Request(`http://${TRADING}/v1/cart/lines`, { method: 'PUT', headers: { origin: `http://${TRADING}`, 'content-type': 'application/json' }, body, duplex: 'half' });
  assert.equal((await handle(request, { address: '203.0.113.7' })).status, 503);
  assert.equal((await browser().send('GET', '/v1/catalogue')).status, 200);
});

test('every refusal is plain text in the chosen language, with nothing of the inside in it', async () => {
  const broken = { ports: { stock: { call: async () => { throw new Error('ERPNext at 10.0.0.1 said no'); } } } };
  const { browser } = setup(broken);
  const shopper = browser();
  const answers = [await shopper.order(), await shopper.send('GET', '/v1/nothing'), await shopper.send('PATCH', '/v1/cart'), await browser('nope.test').send('GET', '/')];
  const inEnglish = [await shopper.send('GET', '/v1/nothing?lang=en'), await shopper.send('POST', '/v1/order?lang=en')];
  for (const { headers, body } of answers) {
    assert.match(body.message, /[\u0600-\u06FF]/);
    assert.equal(headers.get('content-language'), 'ar');
  }
  for (const { headers, body } of inEnglish) {
    assert.match(body.message, /^[A-Z][^\u0600-\u06FF]+\.$/);
    assert.equal(headers.get('content-language'), 'en');
  }
  for (const { body, headers } of [...answers, ...inEnglish]) {
    assert.deepEqual(Object.keys(body).sort(), ['code', 'message', 'ok']);
    assert.doesNotMatch(JSON.stringify([body, [...headers]]), /erp|frappe|10\.0\.0\.1|t_demo|Error/i);
    assert.equal(headers.get('cache-control'), 'no-store');
    assert.equal(headers.get('x-content-type-options'), 'nosniff');
  }
});

test('an unexpected fault is a refusal, and a broken log changes nothing', async () => {
  const table = { ...stores, 'demo-trading': { ...stores['demo-trading'], items: null } };
  const fault = await setup({ table }).browser().send('GET', '/v1/catalogue');
  assert.deepEqual([fault.status, fault.body.code], [503, 'unavailable']);
  const { browser } = setup({ log: () => { throw new Error('disk full'); } });
  assert.equal((await browser().send('GET', '/v1/catalogue')).status, 200);
});

test('nothing the service ships names the engine', () => {
  const root = new URL('../', import.meta.url);
  for (const folder of ['src/', 'messages/', 'fixtures/']) {
    for (const name of readdirSync(new URL(folder, root)).filter((n) => !n.endsWith('.test.mjs'))) {
      assert.doesNotMatch(readFileSync(new URL(folder + name, root), 'utf8'), /frappe|erpnext|hrms|webshop/i, name);
    }
  }
});
