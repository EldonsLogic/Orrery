// QA-014: the repeatable browser pass over web/app, web/marketing and web/public, in English and Arabic.
//   node web/scripts/a11y-browser/run.mjs [app|marketing|public ...] [--only <regex on the address>] [--all]
// --jobs N splits the visits into N parts that run at the same time (the Web check uses 4).
// --all visits every marketing page; without it one article of each kind stands for the rest.
// Needs a build first (`pnpm -C web build`, `node web/scripts/a11y-browser/build-demo.mjs` and `node web/public/scripts/copy-tokens.mjs`) and Chrome (or CHROME_PATH).
// One page is open at a time. It first proves on broken pages that its checks can fail. Exit code 1 on any finding.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch, openPage, serve, staticHandler } from './cdp.mjs';
import { axe, keyboard, openers, reflow, screen } from './checks.mjs';
import { control } from './control.mjs';
import { demoAnswers, demoServer as serveDemo, RECORD_PAGES } from './demo-answers.mjs';
import { dialog, FLOWS } from './flows.mjs';
import { NOT_CHECKED, OPEN } from './open.mjs';
import { part, runParts } from './parts.mjs';
import { exitCode, languageFindings, missingPages, notCheckedFindings, staleEntries, summary } from './verdict.mjs';

const web = fileURLToPath(new URL('../..', import.meta.url));
const axeSource = readFileSync(createRequire(join(web, 'package.json')).resolve('axe-core/axe.min.js'), 'utf8');
const DESKTOP = { width: 1280, height: 800 };
const ZOOMED = { width: 320, height: 256 }; // 1280 x 1024 at 400 %
const PHONE = { width: 360, height: 640 }; // a small phone: what sticks to the foot can cover a whole field (A-35)
const RAIL = { width: 853, height: 533 }; // 1280 x 800 at 150 %: the side navigation is a rail there
const RAIL_PAGES = ['/home/', '/records/customer/', '/departments/accounting/'];
// Pages the product has too, which look different in the demo: they read the plan and the practice company.
const DEMO_FORMS = ['/home/', '/chat/', '/blueprint/', '/approval/', '/reports/', '/departments/sales/'];
const LOCALES = ['en', 'ar'];

/** One exported page for each route: ids (digits, or a segment below a dynamic folder) collapse into one. */
function exportedPages(app, routeOf, folder = 'out') {
  const out = join(web, app, folder);
  if (!existsSync(out)) throw new Error(`${app}/${folder} is missing: run \`pnpm -C web build\`${folder === 'out' ? '' : ' and `node web/scripts/a11y-browser/build-demo.mjs`'} first.`);
  const pages = new Map();
  for (const file of readdirSync(out, { recursive: true }).sort()) {
    const parts = file.split(sep);
    if (parts.at(-1) !== 'index.html' || ['_next', 'design-system', '_not-found'].includes(parts[0])) continue;
    const path = parts.length === 1 ? '/' : `/${parts.slice(0, -1).join('/')}/`;
    const route = routeOf(path);
    if (!pages.has(route)) pages.set(route, path);
  }
  return pages;
}

/** The app's routes, from the page files, so that a new page is picked up without editing this list. */
function appRoutes() {
  const root = join(web, 'app/src/app');
  const found = readdirSync(root, { recursive: true })
    .filter((f) => f === 'page.tsx' || f.endsWith(`${sep}page.tsx`))
    .map((f) => {
      const segments = relative(root, join(root, f, '..')).split(sep).filter((s) => s && !s.startsWith('('));
      // These pages are "not found", or blank, unless the build has the demo and preview switches on.
      const source = readFileSync(join(root, f), 'utf8');
      return { segments, route: `/${segments.join('/')}`, demo: /if \(!(onlineDemo\(\)|live)\) notFound\(\)|LoginPreview/.test(source) };
    })
    .sort((a, b) => a.segments.filter((s) => s.startsWith('[')).length - b.segments.filter((s) => s.startsWith('[')).length);
  const routeOf = (path) => {
    const parts = path.split('/').filter(Boolean);
    const hit = found.find((p) => p.segments.length === parts.length && p.segments.every((s, i) => s.startsWith('[') || s === parts[i]));
    return hit ? hit.route : path;
  };
  return { routes: found, routeOf };
}

const TARGETS = {
  async app() {
    const { routes, routeOf } = appRoutes();
    const built = exportedPages('app', routeOf);
    const demo = exportedPages('app', routeOf, 'out-demo');
    // The root only sends the visitor to /preview/, which is visited as itself.
    const own = routes.filter((r) => r.route !== '/');
    const pages = own.filter((r) => !r.demo).flatMap((r) => built.get(r.route) ?? []);
    const demoPages = own.filter((r) => r.demo).flatMap((r) => demo.get(r.route) ?? []);
    if (built.has('/404/')) pages.push(built.get('/404/'));
    const missing = own.filter((r) => !(r.demo ? demo : built).has(r.route)).map((r) => r.route);
    missingPages('app', pages, built.has('/404/') ? missing : [...missing, '/404/']);
    missingPages('the demo', demoPages, DEMO_FORMS.filter((path) => !existsSync(join(web, 'app/out-demo', path, 'index.html'))));
    demoPages.push(...DEMO_FORMS);
    const server = await serve(staticHandler(join(web, 'app/out')));
    // The demo pages ask the demo's server for what they show; demo-answers.mjs says what it would answer.
    const { handle, unanswered } = serveDemo(demoAnswers(join(web, 'app/src')), staticHandler(join(web, 'app/out-demo')));
    const demoServer = await serve(handle);
    const visits = LOCALES.flatMap((locale) => {
      const app = { locale, storage: { 'platform.locale.v1': locale }, skipLink: true, phone: true };
      const inDemo = { ...app, origin: demoServer.origin, demo: true, unanswered };
      return [
        ...pages.map((path) => ({ ...app, path, rail: RAIL_PAGES.includes(path) })),
        ...demoPages.map((path) => ({ ...inDemo, path: path === '/login/preview/' ? `${path}?tenant=sample-trading` : path })),
        ...RECORD_PAGES.map(({ query, shows }) => ({ ...inDemo, path: `/records/${query}`, shows })),
        ...FLOWS.map((flow) => ({ ...app, path: flow.path, flow })),
      ];
    });
    return { server: { origin: server.origin, close: () => Promise.all([server.close(), demoServer.close()]) }, visits };
  },
  async marketing() {
    // Articles of one kind share their template: one of each kind stands for the rest. Tools are each their own screen.
    const kind = (p) => p.replace(/^(\/(?:ar|en)\/(?:compare|countries|features|glossary|guides|modules|solutions)\/)[^/]+\/$/, '$1*');
    const every = new Set(exportedPages('marketing', (p) => p).values());
    const pages = [...exportedPages('marketing', all ? (p) => p : kind).values()].filter((p) => p !== '/');
    // The sitemaps are the site's own list of what it has: each address in them must have been exported.
    const listed = LOCALES.flatMap((locale) => {
      const file = join(web, 'marketing/out', `sitemap-${locale}.xml`);
      const found = existsSync(file) ? [...readFileSync(file, 'utf8').matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => new URL(m[1]).pathname) : [];
      return found.length ? found : [`sitemap-${locale}.xml`];
    });
    missingPages('marketing', pages, listed.filter((path) => !every.has(path)));
    const server = await serve(staticHandler(join(web, 'marketing/out')));
    return { server, visits: pages.map((path) => ({ path, locale: path.startsWith('/ar') ? 'ar' : 'en', storage: {}, skipLink: true })) };
  },
  async public() {
    const { createHandler } = await import('../../public/src/handler.mjs');
    const { createPreviewHarness, SYNTHETIC_REFS } = await import('../../public/src/preview.mjs');
    const { signToken } = await import('../../public/src/tokens.mjs');
    const secret = (c) => Buffer.alloc(32, c).toString('base64url');
    const keys = Object.fromEntries(['pay', 'accept', 'unsubscribe'].map((p) => [p, { active: 'k1', secrets: { k1: secret(p[0]) } }]));
    const assets = staticHandler(join(web, 'public/static'));
    // A fresh port and limiter for each request: the pass loads the same link many times.
    const server = await serve((path, request) => {
      if (path.endsWith('.css')) return assets(path);
      const { port, seed } = createPreviewHarness(['pay.example.test']);
      seed.invoice(SYNTHETIC_REFS.pay, 'open');
      seed.contact(SYNTHETIC_REFS.unsubscribe);
      seed.document(SYNTHETIC_REFS.accept, 'synthetic-rev-1', 'Quotation Q-0001');
      seed.storefront('sample');
      return createHandler({ keys, port, payHosts: ['pay.example.test'], logger: { error() {} } })(request);
    });
    const link = (purpose) => `/${purpose}/${signToken(keys, { purpose, ref: SYNTHETIC_REFS[purpose], nonce: 'synthetic001', ttlSeconds: 3600 })}`;
    const paths = [link('pay'), link('unsubscribe'), link('accept'), '/store/sample', '/store/none', '/pay/broken'];
    const visits = LOCALES.flatMap((locale) => [
      ...paths.map((p) => ({ path: `${p}?lang=${locale}`, locale })),
      ...[link('unsubscribe'), link('accept')].map((p) => ({ path: `${p}?lang=${locale}`, locale, submit: true })),
    ]);
    missingPages('public', visits, []);
    return { server, visits };
  },
};

async function visit(browser, origin, v, undecided) {
  const found = [];
  let shown = true; // false once any load was not the page asked for, with its real content
  const expect = { expectNotFound: /\/404\/$/.test(v.path), expectPath: v.submit ? undefined : new URL(v.path, origin).pathname, shows: v.shows };
  const on = async (viewport, scheme, label, checks) => {
    const page = await openPage(browser, { ...viewport, scheme, storage: v.storage });
    try {
      await page.goto(origin + v.path);
      if (v.submit) {
        await page.evaluate('document.querySelector("button").focus()');
        await page.press('Enter');
        await new Promise((r) => setTimeout(r, 500));
      }
      const direction = await page.evaluate('({ lang: document.documentElement.lang, dir: document.documentElement.dir })');
      found.push(...languageFindings(direction, v.locale));
      // Before anything else: is this the page that was asked for?
      const wrong = await screen(page, expect);
      shown &&= wrong.length === 0;
      found.push(...wrong.map((f) => `[${label}] ${f}`));
      for (const check of checks) found.push(...(await check(page)).map((f) => `[${label}] ${f}`));
      found.push(...page.thrown.map((error) => `[${label}] crashed: ${error}`));
      found.push(...(v.unanswered?.() ?? []).map((f) => `[${label}] ${f}`));
    } finally {
      await page.close();
    }
  };
  if (v.flow) {
    await on(DESKTOP, 'light', 'dialog', [(p) => dialog(p, v.flow, (open) => axe(open, axeSource, undecided))]);
    return { found, shown };
  }
  await on(DESKTOP, 'light', 'light', [(p) => axe(p, axeSource, undecided), (p) => keyboard(p, v), openers]);
  await on(DESKTOP, 'dark', 'dark', [(p) => axe(p, axeSource, undecided)]);
  await on(ZOOMED, 'light', '320px', [reflow, (p) => keyboard(p, v), openers]);
  if (v.phone) await on(PHONE, 'light', 'phone', [(p) => keyboard(p, v)]);
  if (v.rail) await on(RAIL, 'light', 'rail', [(p) => keyboard(p, v)]);
  return { found: [...new Set(found)], shown };
}

/** What the screen check alone says of a page that is listed as not checked. */
async function look(browser, origin, v) {
  const page = await openPage(browser, { ...DESKTOP, scheme: 'light', storage: v.storage });
  try {
    await page.goto(origin + v.path);
    return await screen(page, { expectPath: new URL(v.path, origin).pathname });
  } finally {
    await page.close();
  }
}

const args = process.argv.slice(2);
const all = args.includes('--all') && Boolean(args.splice(args.indexOf('--all'), 1));
const at = args.indexOf('--only');
const only = at >= 0 ? new RegExp(args.splice(at, 2)[1]) : null;
const option = (name) => {
  const i = args.indexOf(name);
  return i >= 0 ? args.splice(i, 2)[1] : null;
};
const jobs = Number(option('--jobs') ?? 1);
const [k, n] = (option('--part') ?? '1/1').split('/').map(Number);
if (jobs > 1) {
  const passed = [fileURLToPath(import.meta.url), ...args, ...(all ? ['--all'] : []), ...(only ? ['--only', only.source] : [])];
  process.exit(await runParts(jobs, passed));
}
const names = args.length ? args : Object.keys(TARGETS);
const browser = await launch();
let failures = 0;
let known = 0;
let pages = 0;
let skipped = 0; // listed as not checked
let unshown = 0;
let unsure = 0;
try {
  console.log(`Accessibility browser pass (QA-014), ${browser.version}`);
  await control(browser, axeSource);
  console.log('Control: the broken pages were reported, the sound ones were not.');
  for (const name of names) {
    const { server, visits } = await TARGETS[name]();
    try {
      for (const v of part(visits, k, n)) {
        const address = `${name} ${v.locale} ${v.path.replace(/\/(pay|unsubscribe|accept)\/[\w.-]{20,}/, '/$1/<link>')}${v.submit ? ' (sent)' : ''}${v.flow ? ` (${v.flow.name})` : ''}${v.demo ? ' (demo build)' : ''}`;
        if (only && !only.test(address)) continue;
        const target = v.origin ?? server.origin;
        const failed = (error) => [`the check itself failed: ${error.message}`];
        const entry = NOT_CHECKED.find((o) => o.address.test(address));
        let mine;
        if (entry) {
          mine = notCheckedFindings(await look(browser, target, v).catch(failed));
          if (!mine.length) {
            skipped += 1;
            console.log(`NOT checked: ${address}: ${entry.why}`);
          } else unshown += 1;
        } else {
          const { found, shown } = await visit(browser, target, v, (count) => (unsure += count)).catch((error) => ({ found: failed(error), shown: false }));
          if (shown) pages += 1;
          else unshown += 1;
          const listed = found.filter((f) => OPEN.some((o) => o.address.test(address) && o.finding.test(f)));
          if (listed.length) console.log(`\nlisted as open: ${address}\n  ${listed.join('\n  ')}`);
          known += listed.length;
          mine = [...found.filter((f) => !listed.includes(f)), ...staleEntries(OPEN, address, found)];
        }
        failures += mine.length;
        if (mine.length) console.log(`\n${address}\n  ${mine.join('\n  ')}`);
      }
    } finally {
      await server.close();
    }
  }
} finally {
  await browser.close();
}
console.log(`\n${summary({ pages, failures, known, skipped, unshown, unsure })}`);
process.exitCode = exitCode({ failures, unshown, pages, skipped });
