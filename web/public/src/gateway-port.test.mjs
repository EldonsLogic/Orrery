// The signed client against a local gateway stand-in that checks the wire rules on its own (README, "Gateway wire rules").
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { createHash, createHmac, randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { ReadableStream } from 'node:stream/web';
import test, { after, before, beforeEach } from 'node:test';
import { gzipSync } from 'node:zlib';
import { createGatewayPort, gatewayPortFromEnv, signature } from './gateway-port.mjs';
import { createHandler } from './handler.mjs';
import { signConfirmation, signToken, verifyToken } from './tokens.mjs';

const SECRET = 'synthetic-secret-of-the-page-tests-AAAAAAAAA';
const OTHER = 'synthetic-secret-of-the-page-tests-BBBBBBBBB';
const REF = 'ref_synth_0001';
const NONCE = 'nonceAAAAAA1';
const AT = '2030-01-01T00:00:00.000Z';
const EV = { at: AT, docVersion: 'rev-1', locale: 'ar', kid: 'a1' };
const OPS = {
  payStart: { run: (p) => p.payStart(REF, NONCE), path: 'pay-start', ok: { redirect_url: 'https://pay.example.test/c/1' } },
  unsubscribe: { run: (p) => p.unsubscribe(REF, NONCE), path: 'unsubscribe', ok: {} },
  acceptDocument: { run: (p) => p.acceptDocument(REF), path: 'accept-document', ok: { title: 'شروط التوريد', version: 'rev-1' } },
  accept: { run: (p) => p.accept(REF, NONCE, EV), path: 'accept', ok: {} },
  storefront: { run: (p) => p.storefront('demo-shop'), path: 'storefront', ok: { slug: 'demo-shop' } },
};

let url;
let server;
let seen; // verified requests: { path, id, fields }
let seenIds;
let events; // what the page side logged
let reply; // (res, { id, op, fields }) => void, for a verified request
const send = (res, body, { status = 200, type = 'application/json', headers = {} } = {}) => { res.writeHead(status, { 'content-type': type, ...headers }); res.end(typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body)); };
const okFor = (op) => Object.values(OPS).find((o) => o.path === op).ok;
const answer = (over) => (res, { id, op }) => send(res, { request_id: id, status: 'ok', ...okFor(op), ...over });
const status = (s) => (res, { id }) => send(res, { request_id: id, status: s });

before(async () => {
  server = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const body = Buffer.concat(chunks);
    const h = (n) => req.headers[`x-seshna-${n}`] ?? '';
    const signed = ['seshna-public-port-v1', h('key-id'), req.method, req.url, h('time'), h('request-id'), createHash('sha256').update(body).digest('hex')].join('\n');
    const good = h('key-id') === 'g1' && h('signature') === `v1=${createHmac('sha256', SECRET).update(signed).digest('base64url')}`
      && Math.abs(Date.now() / 1000 - Number(h('time'))) <= 60 && !seenIds.has(h('request-id'));
    if (!good) { send(res, { error: 'unauthorized' }, { status: 401 }); return; }
    seenIds.add(h('request-id'));
    const call = { path: req.url, id: h('request-id'), op: req.url.split('/').at(-1), fields: JSON.parse(body.toString('utf8')) };
    seen.push(call);
    reply(res, call);
  });
  await new Promise((done) => { server.listen(0, '127.0.0.1', done); });
  url = `http://127.0.0.1:${server.address().port}`;
});
after(() => { server.closeAllConnections(); server.close(); });
beforeEach(() => { events = []; seen = []; seenIds = new Set(); reply = answer({}); });
const logger = { error: (...a) => events.push(a.join(' ')) };
const mk = (over = {}) => createGatewayPort({ url, logger, keyId: 'g1', secret: SECRET, allowLoopback: true, ...over });
const everyOpThrows = async (port, pattern, why) => { for (const [name, op] of Object.entries(OPS)) await assert.rejects(op.run(port), pattern, `${name}: ${why}`); };

test('each operation sends its signed fields and maps the answer to the port contract', async () => {
  const port = mk();
  assert.deepEqual(await OPS.payStart.run(port), { status: 'ok', redirectUrl: 'https://pay.example.test/c/1' });
  assert.deepEqual(await OPS.unsubscribe.run(port), { status: 'ok' });
  assert.deepEqual(await OPS.acceptDocument.run(port), { title: 'شروط التوريد', version: 'rev-1' });
  assert.deepEqual(await OPS.accept.run(port), { status: 'ok' });
  assert.deepEqual(await OPS.storefront.run(port), { slug: 'demo-shop' });
  await port.accept(REF, NONCE, { at: AT, docVersion: 'rev-1', locale: 'en' });
  assert.deepEqual(seen.map((c) => [c.path, c.fields]), [
    ['/public-links/v1/pay-start', { ref: REF, nonce: NONCE }],
    ['/public-links/v1/unsubscribe', { ref: REF, nonce: NONCE }],
    ['/public-links/v1/accept-document', { ref: REF }],
    ['/public-links/v1/accept', { ref: REF, nonce: NONCE, at: AT, doc_version: 'rev-1', locale: 'ar', link_kid: 'a1' }],
    ['/public-links/v1/storefront', { slug: 'demo-shop' }],
    ['/public-links/v1/accept', { ref: REF, nonce: NONCE, at: AT, doc_version: 'rev-1', locale: 'en', link_kid: null }],
  ]);
  assert.equal(new Set(seen.map((c) => c.id)).size, 6, 'a fresh request id per call');
  for (const c of seen) assert.match(c.id, /^[A-Za-z0-9_-]{22}$/);
});

test('each allowed status passes through; a status of another operation throws', async () => {
  const allowed = { payStart: ['used', 'pending', 'unknown'], unsubscribe: ['used', 'unknown'], accept: ['used', 'unknown', 'stale'], acceptDocument: ['unknown'], storefront: ['unknown'] };
  for (const [name, list] of Object.entries(allowed)) {
    for (const s of ['used', 'pending', 'unknown', 'stale', 'OK', 'error', '', null, 1, ['ok'], undefined, 'constructor']) {
      reply = status(s);
      if (!list.includes(s)) await assert.rejects(OPS[name].run(mk()), /bad answer/, `${name} ${s}`);
      else assert.deepEqual(await OPS[name].run(mk()), ['acceptDocument', 'storefront'].includes(name) ? null : { status: s });
    }
  }
});

test('a wrong secret, a wrong key id, a time outside the window or a used request id is refused, and a refusal throws', async () => {
  await everyOpThrows(mk({ secret: OTHER }), /refused/, 'wrong secret');
  await everyOpThrows(mk({ keyId: 'g2' }), /refused/, 'wrong key id');
  for (const shift of [-120_000, 120_000]) await everyOpThrows(mk({ now: () => Date.now() + shift }), /refused/, `clock ${shift}`);
  assert.equal(seen.length, 0);
  let last; // the same signed request sent twice
  await mk({ fetch: (u, init) => { last = [u, init]; return globalThis.fetch(u, init); } }).unsubscribe(REF, NONCE);
  assert.equal((await globalThis.fetch(last[0], { ...last[1], signal: undefined })).status, 401);
});

test('any changed part of a signed request is refused', async () => {
  const change = (edit) => mk({ fetch: (u, init) => { const r = { u, ...init, headers: { ...init.headers } }; edit(r); return globalThis.fetch(r.u, r); } });
  for (const edit of [
    (r) => { r.body = r.body.replace('0001', '0002'); },
    (r) => { r.u = r.u.replace(/[a-z-]+$/, 'other'); },
    (r) => { r.method = 'PUT'; },
    (r) => { r.headers['x-seshna-key-id'] = 'g2'; },
    (r) => { r.headers['x-seshna-time'] = String(Number(r.headers['x-seshna-time']) + 1); },
    (r) => { r.headers['x-seshna-request-id'] = 'A'.repeat(22); },
    (r) => { delete r.headers['x-seshna-signature']; },
  ]) await assert.rejects(change(edit).unsubscribe(REF, NONCE), /refused/);
  assert.equal(seen.length, 0);
});

test('the key id is part of what is signed: the same secret under another key id gives another signature', () => {
  const parts = { method: 'POST', path: '/p', time: '1', requestId: 'r', body: '{}' };
  assert.notEqual(signature(SECRET, { ...parts, keyId: 'g1' }), signature(SECRET, { ...parts, keyId: 'g2' }));
});

test('error statuses and answers that are not JSON throw, whatever their body says', async () => {
  for (const code of [201, 204, 400, 401, 404, 409, 429, 500, 503]) {
    reply = (res, { id }) => send(res, code === 204 ? '' : { request_id: id, status: 'ok' }, { status: code });
    await assert.rejects(mk().unsubscribe(REF, NONCE), /refused/, String(code));
  }
  reply = (res, { id }) => send(res, { request_id: id, status: 'ok' }, { type: 'text/html' });
  await assert.rejects(mk().unsubscribe(REF, NONCE), /refused/);
  for (const body of ['', 'ok', 'null', '[]', '"ok"', '{"status":"ok"']) {
    reply = (res) => send(res, body);
    await everyOpThrows(mk(), /bad answer/, body);
  }
});

test('an extra, missing or malformed field, or the answer to another request, throws', async () => {
  reply = answer({ note: 'x' });
  await everyOpThrows(mk(), /bad answer/, 'extra field');
  for (const note of [1, null, {}]) { reply = answer({ note }); await everyOpThrows(mk(), /bad answer/, `extra field ${note}`); }
  reply = answer({ request_id: 'A'.repeat(22) });
  await everyOpThrows(mk(), /bad answer/, 'other request id');
  reply = (res, { op }) => send(res, { status: 'ok', ...okFor(op) });
  await everyOpThrows(mk(), /bad answer/, 'no request id');
  reply = (res, { id, op }) => send(res, { request_id: id, status: 'unknown', ...okFor(op), redirect_url: 'https://pay.example.test/' });
  await everyOpThrows(mk(), /bad answer/, 'ok fields on another status');
  reply = (res, { id, op }) => send(res, JSON.stringify({ request_id: id, status: 'ok', ...okFor(op) }).replace(/}$/, ',"__proto__":{"x":1}}'));
  await everyOpThrows(mk(), /bad answer/, '__proto__ field');
  for (const twice of [',"status":"ok"}', ',"stat\\u0075s":"ok"}', ',"request_id":"x","request_id":"ID"}']) {
    reply = (res, { id, op }) => send(res, JSON.stringify({ request_id: id, status: 'ok', ...okFor(op) }).replace(/}$/, twice.replace('ID', id)));
    await everyOpThrows(mk(), /bad answer/, `a repeated field ${twice}`);
  }
  reply = (res, { id }) => send(res, ` { "request_id" : "${id}" ,\n "status":"ok", "title": "a \\"b\\" \\u0634 \\\\", "version":"rev-1" } `);
  assert.deepEqual(await OPS.acceptDocument.run(mk()), { title: 'a "b" ش \\', version: 'rev-1' }, 'spacing and escapes are ordinary JSON');
  for (const [first, last] of [['version', 'title'], ['title', 'version']]) {
    reply = (res, { id }) => send(res, Buffer.concat([Buffer.from(`{"request_id":"${id}","status":"ok","${first}":"rev-1","${last}":"a`), Buffer.from([0xff]), Buffer.from('b"}')]));
    await assert.rejects(OPS.acceptDocument.run(mk()), /bad answer/, `${last} with bytes that are not UTF-8`);
  }
  for (const c of ['\u0000', '\n', '\u007f', '\u0085', '\u202e', '\u202a', '\u2066', '\u2069', '\ud800', '\ufffd']) {
    reply = answer({ title: `Terms ${c} x` });
    await assert.rejects(OPS.acceptDocument.run(mk()), /bad answer/, `title with ${c.charCodeAt(0).toString(16)}`);
  }
  for (const field of ['title', 'version']) { // the replacement character written as a JSON escape is the same character
    reply = (res, { id }) => send(res, JSON.stringify({ request_id: id, status: 'ok', title: 'Terms', version: 'rev-1', [field]: 'aXb' }).replace('aXb', 'a\\ufffdb'));
    await assert.rejects(OPS.acceptDocument.run(mk()), /bad answer/, `${field} with an escaped replacement character`);
  }
  reply = answer({ title: 'شروط\u200f (Terms) 🙂' });
  assert.equal((await OPS.acceptDocument.run(mk())).title, 'شروط\u200f (Terms) 🙂', 'direction marks and emoji are fine');
  for (const [name, bad] of [
    ['payStart', { redirect_url: undefined }], ['payStart', { redirect_url: 'http://pay.example.test/' }], ['payStart', { redirect_url: `https://${'a'.repeat(2048)}` }],
    ['acceptDocument', { title: '' }], ['acceptDocument', { title: 7 }], ['acceptDocument', { title: 't'.repeat(301) }], ['acceptDocument', { version: '' }], ['acceptDocument', { version: 'v\n1' }], ['acceptDocument', { version: undefined }],
    ['storefront', { slug: 'other-shop' }], ['storefront', { slug: undefined }],
  ]) {
    reply = answer(bad);
    await assert.rejects(OPS[name].run(mk()), /bad answer/, `${name} ${JSON.stringify(bad).slice(0, 60)}`);
  }
});

test('an answer over the size cap throws: declared, chunked or compressed', async () => {
  const big = (id) => JSON.stringify({ request_id: id, status: 'ok', pad: 'x'.repeat(200_000) });
  for (const r of [
    (res, { id }) => send(res, big(id)),
    (res, { id }) => { res.writeHead(200, { 'content-type': 'application/json' }); res.write(big(id).slice(0, 9000)); res.end(big(id).slice(9000)); },
    (res, { id }) => send(res, gzipSync(big(id)), { headers: { 'content-encoding': 'gzip' } }),
  ]) { reply = r; await everyOpThrows(mk(), /unreadable answer/, 'too large'); }
});

/** A loopback address that really refuses the connection (fetch itself refuses a few well-known ports, such as 1). */
async function closedPort() {
  const s = createServer();
  await new Promise((done) => { s.listen(0, '127.0.0.1', done); });
  const { port } = s.address();
  await new Promise((done) => { s.close(done); });
  return `http://127.0.0.1:${port}`;
}

test('the time limit is 5 seconds unless set, and never above 30', async (t) => {
  const limits = [];
  t.mock.method(globalThis.AbortSignal, 'timeout', (ms) => { limits.push(ms); return new globalThis.AbortController().signal; });
  await mk().unsubscribe(REF, NONCE);
  await mk({ timeoutMs: 30_000 }).unsubscribe(REF, NONCE);
  assert.deepEqual(limits, [5000, 30_000]);
  assert.throws(() => mk({ timeoutMs: 30_001 }), /bad timeout/);
});

test('the body of a refusal is dropped unread, so its connection is freed', async () => {
  let dropped = 0;
  const body = () => new ReadableStream({ cancel() { dropped++; } });
  for (const init of [{ status: 500 }, { status: 200, headers: { 'content-type': 'text/html' } }]) await assert.rejects(mk({ fetch: async () => new Response(body(), init) }).unsubscribe(REF, NONCE), /refused/);
  assert.equal(dropped, 2);
});

test('no answer in time throws: silent, stalled in the middle, cut off, or nobody listening', async () => {
  const port = mk({ timeoutMs: 80 });
  const start = Date.now();
  reply = () => {};
  await everyOpThrows(port, /no answer/, 'silent');
  reply = (res) => { res.writeHead(200, { 'content-type': 'application/json' }); res.write('{"status":'); };
  await everyOpThrows(port, /unreadable answer/, 'stalled body');
  assert.ok(Date.now() - start < 10_000, 'ten calls end at the limit that was set, not at a longer one');
  reply = (res) => { res.writeHead(200, { 'content-type': 'application/json', 'content-length': '500' }); res.write('{"status":"ok"', () => res.destroy()); };
  await everyOpThrows(mk(), /unreadable answer/, 'cut off');
  await everyOpThrows(mk({ url: await closedPort() }), /no answer/, 'closed port');
});

test('a redirect is never followed', async () => {
  for (const code of [301, 302, 303, 307, 308]) {
    seen = [];
    reply = (res) => { res.writeHead(code, { location: `${url}/public-links/v1/elsewhere` }); res.end(); };
    await everyOpThrows(mk(), /no answer/, String(code));
    assert.deepEqual([...new Set(seen.map((c) => c.op))].sort(), Object.values(OPS).map((o) => o.path).sort());
    assert.equal(seen.length, 5);
  }
});

test('error texts carry no secret, ref, nonce or address', async () => {
  reply = (res) => send(res, { error: `${SECRET} ${REF}` }, { status: 500 });
  for (const port of [mk(), mk({ url: await closedPort() })]) {
    const e = await port.payStart(REF, NONCE).catch((x) => x);
    assert.equal(e.cause, undefined);
    for (const s of [SECRET, REF, NONCE, '127.0.0.1']) assert.ok(!`${e.message}${e.stack}`.includes(s), s);
  }
});

// One line per fault: event, reason, operation, request id. Nothing else, so nothing a visitor or the gateway sent can reach a log.
const LINE = /^public_pages_gateway_fault reason=([a-z0-9_]+) operation=([a-z-]+) request_id=([A-Za-z0-9_-]{22}|none)$/;
test('every fault leaves one event with its reason and the request id the gateway saw, and no value', async () => {
  const faults = [
    ['status_401', () => {}, { secret: OTHER }],
    ['status_503', (res) => send(res, { error: `${REF} ${NONCE}` }, { status: 503 })],
    ['not_json', (res) => send(res, `${REF}`, { type: 'text/html' })],
    ['bad_answer', answer({ note: REF })],
    ['unreadable_answer', (res) => send(res, 'x'.repeat(9000))],
    ['timeout', () => {}, { timeoutMs: 80 }],
    ['timeout', (res) => { res.writeHead(200, { 'content-type': 'application/json' }); res.write('{'); }, { timeoutMs: 80 }],
    ['no_answer', (res) => { res.writeHead(307, { location: `${url}/x` }); res.end(); }],
    ['no_answer', () => {}, { url: await closedPort() }],
  ];
  for (const [reason, r, over = {}] of faults) {
    for (const op of Object.values(OPS)) {
      events = []; seen = []; reply = r;
      await assert.rejects(op.run(mk(over)));
      assert.equal(events.length, 1, reason);
      const [, why, operation, id] = LINE.exec(events[0]) ?? assert.fail(events[0]);
      assert.deepEqual([why, operation], [reason, op.path]);
      assert.notEqual(id, 'none');
      if (seen.length) assert.equal(id, seen[0].id, 'the id the gateway saw');
    }
  }
  events = [];
  await assert.rejects(mk().payStart('short', NONCE));
  assert.deepEqual(events, ['public_pages_gateway_fault reason=bad_argument operation=pay-start request_id=none']);
});

test('an unsubscribe the gateway does not know is logged, because the page shows done; other answers log nothing', async () => {
  for (const op of Object.values(OPS)) await op.run(mk());
  reply = status('used');
  await OPS.unsubscribe.run(mk());
  reply = status('unknown');
  for (const name of ['payStart', 'acceptDocument', 'accept', 'storefront']) await OPS[name].run(mk());
  assert.deepEqual(events, []);
  assert.deepEqual(await OPS.unsubscribe.run(mk()), { status: 'unknown' });
  assert.deepEqual(events, [`public_pages_unsubscribe_unknown request_id=${seen.at(-1).id}`]);
});

test('a log that fails changes nothing', async () => {
  const port = mk({ logger: { error() { throw new Error('log down'); } } });
  reply = status('unknown');
  assert.deepEqual(await OPS.unsubscribe.run(port), { status: 'unknown' });
  reply = status('error');
  await everyOpThrows(port, /bad answer/, 'log down');
});

test('arguments outside the contract never leave the process', async () => {
  const p = mk();
  for (const run of [
    () => p.payStart('short', NONCE), () => p.payStart(REF), () => p.unsubscribe([REF], NONCE), () => p.unsubscribe(REF, 'x'), () => p.acceptDocument(undefined), () => p.storefront('../x'), () => p.storefront('A'),
    ...[{ at: 'now' }, { docVersion: '' }, { docVersion: 'v\n' }, { locale: 'fr' }, { kid: '' }, { kid: 'k'.repeat(17) }].map((bad) => () => p.accept(REF, NONCE, { ...EV, ...bad })),
  ]) await assert.rejects(run(), /bad argument/);
  assert.equal(seen.length, 0);
});

test('the client is refused at creation without an https origin, a key id and a full secret', () => {
  const at = (over) => () => createGatewayPort({ url: 'https://gateway.example.test', keyId: 'g1', secret: SECRET, ...over });
  assert.doesNotThrow(at({}));
  assert.doesNotThrow(at({ url: 'http://[::1]:1', allowLoopback: true }));
  for (const bad of [undefined, '', 'gateway.example.test', 'http://gateway.example.test', 'http://127.0.0.1:1', 'ftp://gateway.example.test', 'https://u:p@gateway.example.test', 'https://gateway.example.test/base', 'https://gateway.example.test/?q=1', 'https://gateway.example.test/#x']) assert.throws(at({ url: bad }), /gateway port/, String(bad));
  assert.throws(at({ url: 'http://gateway.example.test', allowLoopback: true }));
  assert.throws(at({ url: 'http://127.0.0.1.example.test', allowLoopback: true }));
  for (const bad of [{ keyId: undefined }, { keyId: 'a b' }, { secret: undefined }, { secret: SECRET.slice(0, 42) }, { secret: `${SECRET}=` }, { timeoutMs: 0 }, { timeoutMs: Infinity }]) assert.throws(at(bad), /gateway port/);
});

test('a secret that is no random value, or that this repo publishes, is refused', () => {
  const at = (secret) => () => createGatewayPort({ url: 'https://gateway.example.test', keyId: 'g1', secret });
  const published = JSON.parse(readFileSync(new URL('./gateway-port.vectors.json', import.meta.url), 'utf8')).secret;
  for (const bad of ['a'.repeat(43), '0'.repeat(64), 'ab'.repeat(22), 'abcdefgh'.repeat(6), published]) assert.throws(at(bad), /bad secret/, bad);
  for (let i = 0; i < 200; i += 1) assert.doesNotThrow(at(randomBytes(32).toString('base64url')));
});

test('signature test vectors (computed outside this client) match', () => {
  const { key_id: keyId, secret, vectors } = JSON.parse(readFileSync(new URL('./gateway-port.vectors.json', import.meta.url), 'utf8'));
  assert.equal(vectors.length, 3);
  for (const v of vectors) assert.equal(signature(secret, { method: v.method, path: v.path, time: v.time, requestId: v.request_id, body: v.body, keyId }), v.signature, v.path);
});

const linkKeys = { pay: { active: 'k1', secrets: { k1: 'p'.repeat(43) } }, accept: { active: 'a2', secrets: { a1: OTHER, a2: 'b'.repeat(43) } }, unsubscribe: { active: 'k1', secrets: { k1: 'u'.repeat(43) } } };
const ENV = { PUBLIC_GATEWAY_URL: 'https://gateway.example.test', PUBLIC_GATEWAY_KEY_ID: 'prod-1', PUBLIC_GATEWAY_SECRET: SECRET, VERCEL_ENV: 'production' };

test('the port exists only when url, key id and secret are all set and good; otherwise none, and one event without values', () => {
  const logged = [];
  const logger = { error: (...a) => logged.push(a) };
  const from = (env) => { logged.length = 0; return gatewayPortFromEnv(env, logger, linkKeys); };
  assert.ok(from(ENV));
  assert.ok(from({ ...ENV, PUBLIC_GATEWAY_SECRET: `${SECRET}\n` }), 'a pasted line break is trimmed');
  assert.equal(logged.length, 0);
  assert.equal(from({ VERCEL_ENV: 'production' }), null);
  assert.equal(logged.length, 0, 'none set is the normal state before go-live');
  for (const over of [
    ...['PUBLIC_GATEWAY_URL', 'PUBLIC_GATEWAY_KEY_ID', 'PUBLIC_GATEWAY_SECRET'].flatMap((k) => [{ [k]: undefined }, { [k]: '' }, { [k]: ' ' }]),
    ...['http://127.0.0.1:1', 'https://127.0.0.1', 'https://10.0.0.1', 'https://169.254.169.254', 'https://2130706433', 'https://[::1]', 'https://localhost', 'https://localhost.', 'https://a.localhost:8443'].map((u) => ({ PUBLIC_GATEWAY_URL: u })), { PUBLIC_GATEWAY_SECRET: 'short' },
    { PUBLIC_GATEWAY_SECRET: OTHER }, { PUBLIC_RATE_LIMIT_KEY_SECRET: SECRET }, { PUBLIC_RATE_LIMIT_STORE_TOKEN: ` ${SECRET}` },
  ]) {
    assert.equal(from({ ...ENV, ...over }), null, JSON.stringify(over));
    assert.deepEqual(logged, [['public_pages_gateway_port_misconfigured']]);
  }
  assert.ok(from({ ...ENV, PUBLIC_GATEWAY_URL: 'https://gateway.example.test:8443' }), 'a port is allowed');
  for (const none of [null, undefined, {}, [], { pay: {} }]) { // link keys that cannot be read: reuse cannot be ruled out
    logged.length = 0;
    assert.equal(gatewayPortFromEnv(ENV, logger, none), null);
    assert.deepEqual(logged, [['public_pages_gateway_port_misconfigured']]);
  }
  for (const v of ['synthetic', '']) assert.equal(from({ ...ENV, PUBLIC_PREVIEW_ADAPTER: v }), null, 'never next to a preview opt-in');
  assert.equal(gatewayPortFromEnv({ PUBLIC_GATEWAY_URL: 'x' }, { error() { throw new Error('log down'); } }), null);
});

test('a key works only in the kind of deploy its environment name fits; the log line names the setting and no value', () => {
  const logged = [];
  const from = (deploy, keyId, over = {}) => {
    logged.length = 0;
    return gatewayPortFromEnv({ ...ENV, VERCEL_ENV: deploy, PUBLIC_GATEWAY_KEY_ID: keyId, ...over }, { error: (...a) => logged.push(a) }, linkKeys);
  };
  for (const [deploy, keyId] of [['production', 'prod-1'], ['production', 'prodeu-12'], ['preview', 'staging-3'], ['preview', 'test-1']]) {
    assert.ok(from(deploy, keyId), `${deploy} ${keyId}`);
    assert.deepEqual(logged, []);
  }
  const refused = (setting, deploy, keyId, over) => {
    assert.equal(from(deploy, keyId, over), null, `${deploy} ${keyId}`);
    assert.deepEqual(logged, [[`public_pages_gateway_port_misconfigured setting=${setting}`]], `${deploy} ${keyId}`);
  };
  for (const keyId of ['prod-1', 'prodeu-12', 'production-1']) refused('PUBLIC_GATEWAY_KEY_ID', 'preview', keyId);
  refused('PUBLIC_GATEWAY_KEY_ID', 'preview', 'prod-1', { VERCEL_TARGET_ENV: 'staging' });
  for (const keyId of ['staging-3', 'test-1', 'live-1']) refused('PUBLIC_GATEWAY_KEY_ID', 'production', keyId);
  for (const keyId of ['g1', 'prod', 'prod-', 'prod-0', 'prod-01', 'prod-1x', 'Prod-1', 'PROD-1', 'staging', '-1', 'pre-prod-1']) for (const deploy of ['production', 'preview']) refused('PUBLIC_GATEWAY_KEY_ID', deploy, keyId);
  for (const deploy of [undefined, '', 'development', 'staging', 'Production', ' production']) for (const keyId of ['prod-1', 'staging-3']) refused('VERCEL_ENV', deploy, keyId);
});

test('through the page: the key id of the link reaches accept, and any gateway fault is a 503 that shows nothing of it', async () => {
  const h = createHandler({ keys: linkKeys, port: mk(), payHosts: ['pay.example.test'], logger });
  const old = { ...linkKeys, accept: { ...linkKeys.accept, active: 'a1' } }; // a link signed before the rotation to a2
  const token = signToken(old, { purpose: 'accept', ref: REF, nonce: 'nonceAAAAAA1', ttlSeconds: 3600 });
  const v = verifyToken(linkKeys, token, 'accept');
  assert.equal(v.kid, 'a1');
  const c = signConfirmation(linkKeys, { ref: REF, nonce: v.nonce, rev: 'rev-1' });
  const post = (path, body) => h(new Request(`https://public.test${path}`, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body }));
  const accept = () => post(`/accept/${token}`, `v=rev-1&c=${c}`);
  assert.equal((await accept()).status, 200);
  assert.equal(seen[0].fields.link_kid, 'a1');
  const link = (purpose) => `/${purpose}/${signToken(linkKeys, { purpose, ref: REF, nonce: 'nonceAAAAAA1', ttlSeconds: 3600 })}`;
  assert.equal((await post(link('pay'))).status, 303);
  reply = answer({ redirect_url: 'https://other.example.test/c/1' });
  events = [];
  assert.equal((await post(link('pay'))).status, 503);
  assert.deepEqual(events, ['public_pages_pay_redirect_refused'], 'a payment address off the list is visible in the log');
  for (const fault of [(res) => send(res, { error: 'store down' }, { status: 503 }), status('error'), answer({ extra: 1 })]) {
    reply = fault;
    for (const r of [await accept(), await post(link('pay')), await post(link('unsubscribe')), await h(new Request(`https://public.test/accept/${token}`)), await h(new Request('https://public.test/store/demo-shop'))]) {
      assert.equal(r.status, 503);
      assert.doesNotMatch(await r.text(), /gateway|store down/i);
    }
  }
});
