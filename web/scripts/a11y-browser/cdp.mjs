// QA-014: the little of the Chrome DevTools Protocol the browser pass needs, over --remote-debugging-pipe, so it works
// with any installed Chrome and Node 20 without a new dependency. Plus a static server for the exported apps.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { extname, join, normalize } from 'node:path';

const CHROMES = [
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
];

export async function launch() {
  const path = process.env.CHROME_PATH || CHROMES.find((p) => existsSync(p));
  if (!path) throw new Error('No Chrome found. Install Google Chrome or set CHROME_PATH to a Chromium-based browser.');
  const profile = mkdtempSync(join(tmpdir(), 'qa014-chrome-'));
  const args = ['--headless=new', '--remote-debugging-pipe', `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu', '--mute-audio'];
  if (process.env.CI) args.push('--no-sandbox'); // hosted runners block the user-namespace sandbox; the pages are our own build
  const child = spawn(path, args, { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
  const waiting = new Map();
  let id = 0;
  let buffer = '';
  let gone = null; // why Chrome is no longer there: every call then fails at once, naming its page
  const thrown = new Map(); // sessionId -> the errors the page did not catch
  child.stdio[4].setEncoding('utf8');
  child.stdio[4].on('data', (chunk) => {
    const parts = (buffer + chunk).split('\0');
    buffer = parts.pop();
    for (const part of parts) {
      const message = JSON.parse(part);
      if (message.method === 'Runtime.exceptionThrown') {
        const { exception, text } = message.params.exceptionDetails;
        thrown.get(message.sessionId)?.push((exception?.description ?? text).split('\n')[0]);
      }
      const call = waiting.get(message.id);
      if (!call) continue;
      waiting.delete(message.id);
      clearTimeout(call.timer);
      if (message.error) call.reject(new Error(`${call.method}: ${message.error.message}`));
      else call.resolve(message.result);
    }
  });
  const send = (method, params = {}, sessionId) =>
    new Promise((resolve, reject) => {
      if (gone) return reject(new Error(`${method}: ${gone}`));
      id += 1;
      const timer = setTimeout(() => reject(new Error(`${method}: no answer in 60 s`)), 60_000);
      waiting.set(id, { resolve, reject, timer, method });
      child.stdio[3].write(`${JSON.stringify({ id, method, params, sessionId })}\0`);
    });
  const exited = new Promise((resolve) => child.once('exit', resolve));
  child.once('exit', (code, signal) => {
    gone = `Chrome stopped (${signal ?? `exit ${code}`})`;
    for (const call of waiting.values()) {
      clearTimeout(call.timer);
      call.reject(new Error(`${call.method}: ${gone}`));
    }
    waiting.clear();
  });
  child.stdio[3].on('error', () => {}); // writing to a dead Chrome is reported by the exit above
  const close = async () => {
    if (!gone) child.kill();
    await exited;
    try {
      rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    } catch {
      /* Chrome's helpers can still be writing as they exit; a left-over temporary profile must not fail the pass */
    }
  };
  const version = (await send('Browser.getVersion')).product;
  return { send, close, version, thrown };
}

/** One page (never more than one is open); closed by the caller with close(). */
export async function openPage(browser, { width, height, scheme, storage = {} }) {
  const { targetId } = await browser.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await browser.send('Target.attachToTarget', { targetId, flatten: true });
  const send = (method, params) => browser.send(method, params, sessionId);
  await send('Page.enable');
  const thrown = [];
  browser.thrown.set(sessionId, thrown);
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  await send('Emulation.setEmulatedMedia', {
    features: [
      { name: 'prefers-color-scheme', value: scheme },
      { name: 'prefers-reduced-motion', value: 'reduce' },
    ],
  });
  const items = JSON.stringify(Object.entries(storage));
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `try{localStorage.clear();sessionStorage.clear();for(const[k,v]of ${items})localStorage.setItem(k,v)}catch(e){}` });

  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  const KEYS = { Tab: [9], Enter: [13, '\r'], Escape: [27], ' ': [32, ' '] };
  const press = async (key, { shift = false } = {}) => {
    const [code, text] = KEYS[key];
    const base = { key, code: key === ' ' ? 'Space' : key, windowsVirtualKeyCode: code, modifiers: shift ? 8 : 0 };
    await send('Input.dispatchKeyEvent', { type: text ? 'keyDown' : 'rawKeyDown', text, ...base });
    await send('Input.dispatchKeyEvent', { type: 'keyUp', ...base });
  };
  const goto = async (url) => {
    await send('Page.navigate', { url });
    // Loaded, fonts in, and the DOM quiet for 200 ms (client rendering after hydration).
    await evaluate(`new Promise((done) => {
      const settle = () => document.fonts.ready.then(() => { let t; const o = new MutationObserver(() => { clearTimeout(t); t = setTimeout(end, 200); });
        const end = () => { o.disconnect(); done(); }; o.observe(document, { subtree: true, childList: true, attributes: true }); t = setTimeout(end, 200); setTimeout(end, 4000); });
      if (document.readyState === 'complete') settle(); else addEventListener('load', settle, { once: true });
    })`);
  };
  const close = () => {
    browser.thrown.delete(sessionId);
    return browser.send('Target.closeTarget', { targetId });
  };
  return { send, evaluate, press, goto, thrown, close };
}

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png', '.ico': 'image/x-icon', '.txt': 'text/plain', '.webmanifest': 'application/manifest+json', '.xml': 'text/xml' };

export function staticHandler(root) {
  return (path) => {
    let file = join(root, normalize(decodeURIComponent(path)));
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
    if (!existsSync(file)) return new Response('not found', { status: 404 });
    return new Response(readFileSync(file), { headers: { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' } });
  };
}

/** Serves `handle(pathWithQuery, request)` on a free loopback port. */
export async function serve(handle) {
  const server = createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const url = new URL(req.url, `http://${req.headers.host}`);
    const request = new Request(url, { method: req.method, headers: req.headers, body: ['GET', 'HEAD'].includes(req.method) ? undefined : Buffer.concat(chunks) });
    const response = await handle(url.pathname, request);
    const headers = Object.fromEntries(response.headers);
    res.writeHead(response.status, headers);
    res.end(Buffer.from(await response.arrayBuffer()));
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return { origin: `http://127.0.0.1:${server.address().port}`, close: () => new Promise((resolve) => { server.closeAllConnections(); server.close(resolve); }) };
}
