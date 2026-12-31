// A real link from the store to its effect in one piece (WEB-061): signs what `issue_link` gave, opens the page and presses its button,
// over the page's own handler and its real client. Started by services/gateway/tests/test_web_061_route_postgres.py. Never part of a
// deploy; synthetic data only. Prints one object per link: the status of the page and of the button, the title shown, the address given.
import { createGatewayPort } from './gateway-port.mjs';
import { createHandler } from './handler.mjs';
import { signToken } from './tokens.mjs';

const { GATEWAY_URL, GATEWAY_KEY_ID, GATEWAY_SECRET, LINKS } = process.env;
const ORIGIN = 'https://pages.example.test';
const keys = Object.fromEntries(['pay', 'accept', 'unsubscribe'].map((p) => [p, { active: `${p[0]}1`, secrets: { [`${p[0]}1`]: p[0].repeat(43) } }]));
const handle = createHandler({
  keys, payHosts: ['pay.example.test'], logger: { error() {} },
  port: createGatewayPort({ url: GATEWAY_URL, keyId: GATEWAY_KEY_ID, secret: GATEWAY_SECRET, allowLoopback: true, timeoutMs: 20_000, logger: { error() {} } }),
});

const results = [];
for (const { purpose, ref, nonce } of JSON.parse(LINKS)) {
  const url = `${ORIGIN}/${purpose}/${signToken(keys, { purpose, ref, nonce, ttlSeconds: 3600 })}`;
  const page = await handle(new Request(url));
  const text = await page.text();
  const field = (name) => new RegExp(`name="${name}" value="([^"]*)"`).exec(text)?.[1] ?? '';
  const pressed = await handle(new Request(url, {
    method: 'POST', headers: { origin: ORIGIN, 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ v: field('v'), c: field('c') }).toString(),
  }));
  results.push({ purpose, opened: page.status, terms: text.includes('Terms of t_a'), pressed: pressed.status, location: pressed.headers.get('location') });
}
console.log(JSON.stringify(results));
