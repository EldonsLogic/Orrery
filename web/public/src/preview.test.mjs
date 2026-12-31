// WEB-059: the synthetic preview adapter. It switches on only for a preview deploy that opts in (every other state fails
// closed) and it only ever touches synthetic refs.
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';
import process from 'node:process';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runConformance } from './conformance.mjs';
import { createHandler } from './handler.mjs';
import { SYNTHETIC_REFS, createPreviewHarness, previewPortFromEnv } from './preview.mjs';
import { signToken } from './tokens.mjs';

const keys = { pay: { active: 'k1', secrets: { k1: 'p'.repeat(43) } }, accept: { active: 'k1', secrets: { k1: 'a'.repeat(43) } }, unsubscribe: { active: 'k1', secrets: { k1: 'u'.repeat(43) } } };
const ON = { VERCEL_ENV: 'preview', VERCEL_TARGET_ENV: 'preview', PUBLIC_PREVIEW_ADAPTER: 'synthetic' };
const HOSTS = ['pay.example.test'];
const quiet = { error() {} };
const link = (purpose, ref = SYNTHETIC_REFS[purpose]) => `/${purpose}/${signToken(keys, { purpose, ref, nonce: randomBytes(9).toString('base64url'), ttlSeconds: 600 })}`;
const call = (h, path, init) => h(new Request(`https://public.test${path}`, init));
const POST = { method: 'POST' };
const handlerWith = (over = {}) => createHandler({ keys, port: previewPortFromEnv(ON, HOSTS, quiet), payHosts: HOSTS, logger: quiet, ...over });
/** GETs the accept confirm page and returns the POST a browser would send from its form. */
const confirmForm = async (h, path) => {
  const page = await (await call(h, path)).text();
  const field = (name) => new RegExp(`name="${name}" value="([^"]+)"`).exec(page)[1];
  return { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ v: field('v'), c: field('c') }).toString() };
};

test('gate: on only for a preview deploy that also opts in', () => {
  assert.ok(previewPortFromEnv(ON, HOSTS, quiet));
});

test('gate: every other environment is refused', () => {
  const off = [
    {},
    { VERCEL_ENV: 'preview' }, // preview without the opt-in: the "keys but no port" setup
    { PUBLIC_PREVIEW_ADAPTER: 'synthetic' },
    ...[undefined, 'production', '', 'Preview', 'PREVIEW', ' preview', 'preview ', 'development', 'staging'].map((v) => ({ ...ON, VERCEL_ENV: v })),
    { VERCEL_ENV: 'preview', PUBLIC_PREVIEW_ADAPTER: 'synthetic' }, // a missing target is a missing signal: refused
    ...[undefined, 'production', '', 'development', 'staging', 'Preview'].map((v) => ({ ...ON, VERCEL_TARGET_ENV: v })),
    ...['', '1', 'true', 'Synthetic', 'synthetic '].map((v) => ({ ...ON, PUBLIC_PREVIEW_ADAPTER: v })),
  ];
  for (const env of off) assert.equal(previewPortFromEnv(env, HOSTS, quiet), null, JSON.stringify(env));
});

test('gate: a refused opt-in is logged by a stable event name, with no values', () => {
  const seen = [];
  const logger = { error: (...a) => seen.push(a) };
  previewPortFromEnv({ ...ON, VERCEL_ENV: 'production' }, HOSTS, logger);
  assert.deepEqual(seen, [['public_pages_preview_adapter_refused']]);
  seen.length = 0;
  previewPortFromEnv({ VERCEL_ENV: 'production' }, HOSTS, logger); // nothing asked, nothing logged
  assert.deepEqual(seen, []);
  const broken = { error: () => { throw new Error('log sink down'); } };
  assert.equal(previewPortFromEnv({ ...ON, VERCEL_ENV: 'production' }, HOSTS, broken), null);
});

test('handler backstop: a synthetic port is dropped when the handler runs as production', async () => {
  const h = handlerWith({ production: true });
  for (const purpose of ['pay', 'unsubscribe', 'accept']) assert.equal((await call(h, link(purpose), POST)).status, 503, purpose);
  assert.equal((await call(h, '/store/demo-shop')).status, 503);
});

test('synthetic links complete: pay 303 to the configured host, unsubscribe and accept 200, then single use', async () => {
  const h = handlerWith();
  const pay = await call(h, link('pay'), POST);
  assert.equal(pay.status, 303);
  assert.equal(pay.headers.get('location'), 'https://pay.example.test/synthetic-checkout');
  assert.equal((await call(h, link('unsubscribe'), POST)).status, 200);
  const accept = link('accept');
  const form = await confirmForm(h, accept);
  assert.equal((await call(h, accept, form)).status, 200);
  assert.equal((await call(h, accept, form)).status, 409);
});

test('no pay host configured: the synthetic pay link fails closed', async () => {
  const h = createHandler({ keys, port: previewPortFromEnv(ON, [], quiet), payHosts: [], logger: quiet });
  assert.equal((await call(h, link('pay'), POST)).status, 503);
});

test('synthetic data only: a correctly signed link for any other ref answers 503, never "done"', async () => {
  const h = handlerWith();
  const other = 'ref_not_synthetic_01';
  assert.equal((await call(h, link('unsubscribe', other), POST)).status, 503);
  assert.equal((await call(h, link('pay', other), POST)).status, 503);
  assert.equal((await call(h, link('accept', other))).status, 503);
});

test('the preview port keeps the port contract (conformance suite, refs moved into the synthetic namespace)', async () => {
  const synth = (fn) => (ref, ...rest) => fn(`synthetic_${ref}`, ...rest);
  const moved = (o) => Object.fromEntries(Object.entries(o).map(([name, fn]) => [name, synth(fn)]));
  const results = await runConformance(() => {
    const { port, seed, alerts, acceptance, subscribed, checkout } = createPreviewHarness(HOSTS);
    const unmoved = (ref) => ref.replace(/^synthetic_/, '');
    return { port: moved(port), seed: moved(seed), acceptance: synth(acceptance), subscribed: synth(subscribed), checkout: (url) => unmoved(checkout(url) ?? ''), alerts: () => alerts().map((a) => ({ ...a, ref: unmoved(a.ref) })) };
  });
  assert.deepEqual(results.filter((r) => !r.ok), []);
});

const VARS = ['VERCEL_ENV', 'VERCEL_TARGET_ENV', 'PUBLIC_PREVIEW_ADAPTER', 'PUBLIC_LINK_KEYS', 'PUBLIC_PAY_HOSTS', 'PUBLIC_RATE_LIMIT_STORE_URL', 'PUBLIC_RATE_LIMIT_STORE_TOKEN', 'PUBLIC_RATE_LIMIT_KEY_SECRET', 'PUBLIC_GATEWAY_URL', 'PUBLIC_GATEWAY_KEY_ID', 'PUBLIC_GATEWAY_SECRET'];
const setEnv = (o) => { for (const n of VARS) if (o[n] === undefined) delete process.env[n]; else process.env[n] = o[n]; };
let loads = 0;
/** Loads the real function entry with exactly this environment (a fresh module each time). */
async function entry(vars) {
  const saved = Object.fromEntries(VARS.map((n) => [n, process.env[n]]));
  const { error } = globalThis.console;
  globalThis.console.error = () => {};
  setEnv(vars);
  try {
    const mod = await import(`../api/index.mjs?load=${++loads}`);
    return (path, init) => mod.default.fetch(new Request(`https://public.test${path}`, init));
  } finally { setEnv(saved); globalThis.console.error = error; }
}
const DEPLOY = { PUBLIC_LINK_KEYS: JSON.stringify(keys), PUBLIC_PAY_HOSTS: HOSTS[0] };

test('function entry: preview with the opt-in completes a synthetic link', async () => {
  const f = await entry({ ...DEPLOY, ...ON });
  assert.equal((await f(link('unsubscribe'), POST)).status, 200);
  assert.equal((await f(link('pay'), POST)).status, 303);
});

test('function entry: production never gets the adapter, even with the opt-in set', async () => {
  for (const env of [{ VERCEL_ENV: 'production', VERCEL_TARGET_ENV: 'production' }, { VERCEL_ENV: 'production' }, { VERCEL_ENV: 'production', VERCEL_TARGET_ENV: 'preview' }, { VERCEL_ENV: 'preview', VERCEL_TARGET_ENV: 'production' }, {}]) {
    const f = await entry({ ...DEPLOY, ...env, PUBLIC_PREVIEW_ADAPTER: 'synthetic' });
    for (const purpose of ['pay', 'unsubscribe', 'accept']) assert.equal((await f(link(purpose), POST)).status, 503, `${purpose} ${JSON.stringify(env)}`);
    assert.equal((await f('/store/demo-shop')).status, 503);
  }
});

test('function entry: preview setups without the adapter (503 with keys, 400 for a bad token, 503 without keys)', async () => {
  const noPort = await entry({ ...DEPLOY, VERCEL_ENV: 'preview' });
  assert.equal((await noPort(link('unsubscribe'))).status, 503);
  assert.equal((await noPort('/unsubscribe/x')).status, 400);
  const noKeys = await entry({ VERCEL_ENV: 'preview' });
  for (const p of ['/pay/x', '/unsubscribe/x', '/accept/x']) assert.equal((await noKeys(p)).status, 503, p);
});

const GATEWAY = { PUBLIC_GATEWAY_URL: 'https://gateway.example.test', PUBLIC_GATEWAY_KEY_ID: 'prod-1', PUBLIC_GATEWAY_SECRET: 'synthetic-secret-of-the-page-tests-AAAAAAAAA' };
test('function entry: the gateway port is used only when fully set and no preview adapter is named (WEB-061)', async (t) => {
  const asked = [];
  t.mock.method(globalThis, 'fetch', async (u) => { asked.push(u); throw new Error('no network in tests'); });
  for (const [vars, calls] of [
    [GATEWAY, 1],
    [{ ...GATEWAY, PUBLIC_GATEWAY_KEY_ID: undefined }, 0],
    [{ ...GATEWAY, PUBLIC_GATEWAY_SECRET: keys.pay.secrets[keys.pay.active] }, 0],
    [{ ...GATEWAY, PUBLIC_PREVIEW_ADAPTER: 'synthetic' }, 0],
  ]) {
    asked.length = 0;
    const f = await entry({ ...DEPLOY, VERCEL_ENV: 'production', VERCEL_TARGET_ENV: 'production', ...vars });
    assert.equal((await f(link('unsubscribe'), POST)).status, 503);
    assert.deepEqual(asked, Array(calls).fill('https://gateway.example.test/public-links/v1/unsubscribe'));
  }
});

test('function entry: a preview or an unknown deploy that holds production settings asks no gateway and answers 503 (WEB-061)', async (t) => {
  const asked = [];
  t.mock.method(globalThis, 'fetch', async (u) => { asked.push(u); throw new Error('no network in tests'); });
  for (const [vars, calls] of [
    [{ VERCEL_ENV: 'preview', VERCEL_TARGET_ENV: 'preview' }, 0],
    [{ VERCEL_ENV: 'preview', VERCEL_TARGET_ENV: 'staging' }, 0],
    [{}, 0],
    [{ VERCEL_ENV: 'preview', VERCEL_TARGET_ENV: 'staging', PUBLIC_GATEWAY_KEY_ID: 'staging-3' }, 1],
  ]) {
    asked.length = 0;
    const f = await entry({ ...DEPLOY, ...GATEWAY, ...vars });
    assert.equal((await f('/store/demo-shop')).status, 503); // needs no token, so anyone who can open the deploy could cause a call
    assert.equal(asked.length, calls, JSON.stringify(vars));
  }
});

test('only the preview gate and the gateway client hand the function entry a port', () => {
  const api = readFileSync(new URL('../api/index.mjs', import.meta.url), 'utf8');
  assert.match(api, /port: previewPortFromEnv\(process\.env, payHosts\) \?\? gatewayPortFromEnv\(process\.env, console, keys\),/);
  assert.doesNotMatch(api, /fixture-port|createPreviewHarness/);
});

test('functions are pinned to one region (the value is a founder decision, see README)', () => {
  const v = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'));
  assert.equal(v.regions.length, 1);
  assert.match(v.regions[0], /^[a-z]{3}\d$/);
});
