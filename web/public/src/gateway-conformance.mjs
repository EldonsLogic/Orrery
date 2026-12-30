// The port conformance suite (conformance.mjs, unchanged) over the real client (gateway-port.mjs), the gateway's route and PostgreSQL
// (WEB-061). Started by services/gateway/tests/test_web_061_route_postgres.py, which serves both addresses on loopback: the route as it
// is, and a synthetic side that seeds the store and answers what is in it. Never part of a deploy; synthetic data only.
// Prints the ids of the checks that passed; ends with an error that names every failed one.
import { assertConformance } from './conformance.mjs';
import { createGatewayPort } from './gateway-port.mjs';

const { GATEWAY_URL, GATEWAY_KEY_ID, GATEWAY_SECRET, SYNTHETIC_SIDE_URL } = process.env;

/** Any value a seed or a question gives back; a fault throws, so the check fails. */
async function side(name, ...args) {
  const res = await globalThis.fetch(SYNTHETIC_SIDE_URL, { method: 'POST', body: JSON.stringify([name, args]) });
  if (res.status !== 200) throw new Error(`synthetic side: ${name} answered ${res.status}`);
  return res.json();
}
const asks = (names) => Object.fromEntries(names.map((name) => [name, (...args) => side(name, ...args)]));

async function createGatewayHarness() {
  await side('reset'); // a fresh store for each check
  return {
    port: createGatewayPort({
      url: GATEWAY_URL, keyId: GATEWAY_KEY_ID, secret: GATEWAY_SECRET, allowLoopback: true, timeoutMs: 20_000, logger: { error() {} },
    }),
    seed: asks(['invoice', 'contact', 'document', 'revoke', 'storefront']),
    ...asks(['alerts', 'acceptance', 'subscribed', 'checkout']),
  };
}

const results = await assertConformance(createGatewayHarness);
console.log(JSON.stringify(results.map((r) => r.id)));
