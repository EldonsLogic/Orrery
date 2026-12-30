// The signed client against a local gateway stand-in that checks the wire rules on its own (README, "Gateway wire rules").
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { createHash, createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import test, { after, before, beforeEach } from 'node:test';
import { gzipSync } from 'node:zlib';
import { createGatewayPort, gatewayPortFromEnv, signature } from './gateway-port.mjs';
import { createHandler } from './handler.mjs';
import { signConfirmation, signToken, verifyToken } from './tokens.mjs';

const SECRET = 'g'.repeat(43);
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
    const signed = ['seshna-public-port-v1', req.method, req.url, h('time'), h('request-id'), createHash('sha256').update(body).digest('hex')].join('\n');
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
beforeEach(() => { seen = []; seenIds = new Set(); reply = answer({}); });
const mk = (over = {}) => createGatewayPort({ url, keyId: 'g1', secret: SECRET, allowLoopback: true, ...over });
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
  await everyOpThrows(mk({ secret: 'x'.repeat(43) }), /refused/, 'wrong secret');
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
    (r) => { r.headers['x-seshna-time'] = String(Number(r.headers['x-seshna-time']) + 1); },
    (r) => { r.headers['x-seshna-request-id'] = 'A'.repeat(22); },
    (r) => { delete r.headers['x-seshna-signature']; },
  ]) await assert.rejects(change(edit).unsubscribe(REF, NONCE), /refused/);
  assert.equal(seen.length, 0);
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
  reply = answer({ request_id: 'A'.repeat(22) });
  await everyOpThrows(mk(), /bad answer/, 'other request id');
  reply = (res, { op }) => send(res, { status: 'ok', ...okFor(op) });
  await everyOpThrows(mk(), /bad answer/, 'no request id');
  reply = (res, { id, op }) => send(res, { request_id: id, status: 'unknown', ...okFor(op), redirect_url: 'https://pay.example.test/' });
  await everyOpThrows(mk(), /bad answer/, 'ok fields on another status');
  reply = (res, { id, op }) => send(res, JSON.stringify({ request_id: id, status: 'ok', ...okFor(op) }).replace(/}$/, ',"__proto__":{"x":1}}'));
  await everyOpThrows(mk(), /bad answer/, '__proto__ field');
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
  await everyOpThrows(mk({ url: 'http://127.0.0.1:1' }), /no answer/, 'closed port');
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
  for (const port of [mk(), mk({ url: 'http://127.0.0.1:1' })]) {
    const e = await port.payStart(REF, NONCE).catch((x) => x);
    assert.equal(e.cause, undefined);
    for (const s of [SECRET, REF, NONCE, '127.0.0.1']) assert.ok(!`${e.message}${e.stack}`.includes(s), s);
  }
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
  for (const bad of [{ keyId: undefined }, { keyId: 'a b' }, { secret: undefined }, { secret: 'g'.repeat(42) }, { secret: `${'g'.repeat(43)}=` }, { timeoutMs: 0 }, { timeoutMs: Infinity }]) assert.throws(at(bad), /gateway port/);
});

test('signature test vectors (computed outside this client) match', () => {
  const { secret, vectors } = JSON.parse(readFileSync(new URL('./gateway-port.vectors.json', import.meta.url), 'utf8'));
  assert.equal(vectors.length, 3);
  for (const v of vectors) assert.equal(signature(secret, { method: v.method, path: v.path, time: v.time, requestId: v.request_id, body: v.body }), v.signature, v.path);
});

const linkKeys = { pay: { active: 'k1', secrets: { k1: 'p'.repeat(43) } }, accept: { active: 'a2', secrets: { a1: 'a'.repeat(43), a2: 'b'.repeat(43) } }, unsubscribe: { active: 'k1', secrets: { k1: 'u'.repeat(43) } } };
const ENV = { PUBLIC_GATEWAY_URL: 'https://gateway.example.test', PUBLIC_GATEWAY_KEY_ID: 'g1', PUBLIC_GATEWAY_SECRET: SECRET };

test('the port exists only when url, key id and secret are all set and good; otherwise none, and one event without values', () => {
  const logged = [];
  const logger = { error: (...a) => logged.push(a) };
  const from = (env) => { logged.length = 0; return gatewayPortFromEnv(env, logger, linkKeys); };
  assert.ok(from(ENV));
  assert.ok(from({ ...ENV, PUBLIC_GATEWAY_SECRET: `${SECRET}\n` }), 'a pasted line break is trimmed');
  assert.equal(logged.length, 0);
  assert.equal(from({}), null);
  assert.equal(logged.length, 0, 'none set is the normal state before go-live');
  for (const over of [
    ...Object.keys(ENV).flatMap((k) => [{ [k]: undefined }, { [k]: '' }, { [k]: ' ' }]),
    { PUBLIC_GATEWAY_URL: 'http://127.0.0.1:1' }, { PUBLIC_GATEWAY_SECRET: 'short' },
    { PUBLIC_GATEWAY_SECRET: 'a'.repeat(43) }, { PUBLIC_RATE_LIMIT_KEY_SECRET: SECRET }, { PUBLIC_RATE_LIMIT_STORE_TOKEN: ` ${SECRET}` },
  ]) {
    assert.equal(from({ ...ENV, ...over }), null, JSON.stringify(over));
    assert.deepEqual(logged, [['public_pages_gateway_port_misconfigured']]);
  }
  for (const v of ['synthetic', '']) assert.equal(from({ ...ENV, PUBLIC_PREVIEW_ADAPTER: v }), null, 'never next to a preview opt-in');
  assert.equal(gatewayPortFromEnv({ PUBLIC_GATEWAY_URL: 'x' }, { error() { throw new Error('log down'); } }), null);
});

test('through the page: the key id of the link reaches accept, and any gateway fault is a 503 that shows nothing of it', async () => {
  const h = createHandler({ keys: linkKeys, port: mk(), payHosts: ['pay.example.test'] });
  const old = { ...linkKeys, accept: { ...linkKeys.accept, active: 'a1' } }; // a link signed before the rotation to a2
  const token = signToken(old, { purpose: 'accept', ref: REF, ttlSeconds: 3600 });
  const v = verifyToken(linkKeys, token, 'accept');
  assert.equal(v.kid, 'a1');
  const c = signConfirmation(linkKeys, { ref: REF, nonce: v.nonce, rev: 'rev-1' });
  const post = (path, body) => h(new Request(`https://public.test${path}`, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body }));
  const accept = () => post(`/accept/${token}`, `v=rev-1&c=${c}`);
  assert.equal((await accept()).status, 200);
  assert.equal(seen[0].fields.link_kid, 'a1');
  const link = (purpose) => `/${purpose}/${signToken(linkKeys, { purpose, ref: REF, ttlSeconds: 3600 })}`;
  assert.equal((await post(link('pay'))).status, 303);
  for (const fault of [(res) => send(res, { error: 'store down' }, { status: 503 }), status('error'), answer({ extra: 1 })]) {
    reply = fault;
    for (const r of [await accept(), await post(link('pay')), await post(link('unsubscribe')), await h(new Request(`https://public.test/accept/${token}`)), await h(new Request('https://public.test/store/demo-shop'))]) {
      assert.equal(r.status, 503);
      assert.doesNotMatch(await r.text(), /gateway|store down/i);
    }
  }
});
