// For tests: a browser without scripts in front of the pages. It keeps its cookie, sends forms as a browser does and
// follows a redirect.
import { readFileSync } from 'node:fs';
import { URL, URLSearchParams } from 'node:url';
import { createFakes } from './fakes.mjs';
import { createHandler } from './http.mjs';
import { createPages } from './pages.mjs';

export const stores = JSON.parse(readFileSync(new URL('../fixtures/stores.json', import.meta.url), 'utf8'));
export const TRADING = 'demo-trading.localhost';
export const GIFTS = 'demo-gifts.localhost';
/** The first store with something changed. */
export const with1 = (change) => ({ ...stores, 'demo-trading': { ...stores['demo-trading'], ...change } });

/** `real`: as on a public host, with ports that do not say they are made up. */
export function setup({ table = stores, ports: change = {}, real = false, ...options } = {}) {
  const clock = { t: Date.parse('2026-01-01T10:00:00Z') };
  const now = () => clock.t;
  const { botCheck, calls, faults, ...ports } = createFakes({ stores: table, stockOnHand: 1000, now });
  if (real) for (const port of [botCheck, ...Object.values(ports)]) delete port.synthetic;
  const handle = createHandler({ stores: table, ports: { ...ports, ...change }, botCheck, mode: real ? 'production' : 'local', now, ...options });
  const log = [];
  const page = createPages({ handle, stores: table, now, log: (entry) => log.push(entry) });

  function browser(host = TRADING, address = '203.0.113.7') {
    const site = `${real ? 'https' : 'http'}://${host}`;
    const self = { cookie: '' };
    self.send = async (method, path, body, headers = {}) => {
      const response = await page(new Request(`${site}${path}`, {
        method, body, duplex: 'half',
        headers: { ...(self.cookie && { cookie: self.cookie }), ...(method === 'POST' && { origin: site, 'content-type': 'application/x-www-form-urlencoded' }), ...headers },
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
  return { browser, clock, page, handle, log, calls, faults, ports };
}
export const add = (shopper, itemRef = 'ITEM-A', quantity = 1, lang = 'en') => shopper.post(`/cart?lang=${lang}`, { itemRef, quantity });
/** What a person reads: no markup, no hidden parts of the head. */
export const words = (html) => html.replace(/<head>[\s\S]*<\/head>/, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
export const heading = (html) => /<h1[^>]*>([\s\S]*?)<\/h1>/.exec(html)?.[1].replace(/<[^>]+>/g, '');
