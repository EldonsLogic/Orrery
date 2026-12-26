// Local server for the storefront and its pages: this machine only, made-up data. Run: STOREFRONT_MODE=local node web/storefront/src/server.mjs
// It is not a way to host the service: createHandler refuses every request with these ports outside local mode.
import { Buffer } from 'node:buffer';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { Readable } from 'node:stream';
import { fileURLToPath, URL } from 'node:url';
import { createFakes } from './fakes.mjs';
import { badRequest, createHandler } from './http.mjs';
import { createPages } from './pages.mjs';

/** Local mode only when it is asked for by name; anything else is production. */
export const modeOf = (env) => (env.STOREFRONT_MODE === 'local' ? 'local' : 'production');

const HOST = /^[a-z0-9.-]+(:[0-9]{1,5})?$/i;

/** Listens on the loopback address only. Resolves to the running server. */
export function serve(handle, port = 0) {
  const server = createServer(async (req, res) => {
    let response;
    try {
      const { host = '' } = req.headers;
      // The address must be a plain path, so it can never bring a host of its own.
      if (!HOST.test(host) || !/^\/(?!\/)/.test(req.url)) throw new Error('bad address');
      const body = req.method === 'GET' || req.method === 'HEAD' ? undefined : Readable.toWeb(req);
      const request = new Request(`http://${host}${req.url}`, { method: req.method, headers: Object.entries(req.headers), body, duplex: 'half' });
      response = await handle(request, { address: req.socket.remoteAddress });
    } catch {
      response = badRequest();
    }
    res.writeHead(response.status, Object.fromEntries(response.headers));
    res.end(Buffer.from(await response.arrayBuffer()));
  });
  server.requestTimeout = 10000;
  server.headersTimeout = 10000;
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => resolve(server));
  });
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const stores = JSON.parse(readFileSync(new URL('../fixtures/stores.json', import.meta.url), 'utf8'));
  const { stock, figures, payments, shipping } = createFakes({ stores });
  const ports = { stock, figures, payments, shipping };
  const mode = modeOf(process.env);
  const log = (entry) => console.log(JSON.stringify(entry));
  const handle = createHandler({ stores, ports, mode, log });
  const server = await serve(createPages({ handle, stores, log }), 8787);
  if (mode !== 'local') console.log('Every page and route is refused: start with STOREFRONT_MODE=local.');
  const { port } = server.address();
  for (const store of Object.values(stores)) console.log(`http://${store.hosts[0]}:${port}/`);
}
