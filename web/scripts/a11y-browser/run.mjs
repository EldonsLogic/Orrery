// QA-014: the repeatable browser pass over web/app, web/marketing and web/public, in English and Arabic.
//   node web/scripts/a11y-browser/run.mjs [app|marketing|public ...] [--only <regex on the address>] [--all]
// --jobs N splits the visits into N parts that run at the same time (the Web check uses 4).
// --all visits every marketing page; without it one article of each kind stands for the rest.
// Needs a build first (`pnpm -C web build`, and `node web/public/scripts/copy-tokens.mjs`) and Chrome (or CHROME_PATH).
// One page is open at a time. It first proves on a broken page that each check can fail. Exit code 1 on any finding.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch, openPage, serve, staticHandler } from './cdp.mjs';
import { axe, keyboard, openers, reflow } from './checks.mjs';
import { control } from './control.mjs';
import { dialog, FLOWS } from './flows.mjs';
import { OPEN } from './open.mjs';
import { part, runParts } from './parts.mjs';

const web = fileURLToPath(new URL('../..', import.meta.url));
const axeSource = readFileSync(createRequire(join(web, 'package.json')).resolve('axe-core/axe.min.js'), 'utf8');
const DESKTOP = { width: 1280, height: 800 };
const ZOOMED = { width: 320, height: 256 }; // 1280 x 1024 at 400 %
const LOCALES = ['en', 'ar'];

/** One exported page for each route: ids (digits, or a segment below a dynamic folder) collapse into one. */
function exportedPages(app, routeOf) {
  const out = join(web, app, 'out');
  if (!existsSync(out)) throw new Error(`${app}/out is missing: run \`pnpm -C web build\` first.`);
  const pages = new Map();
  for (const file of readdirSync(out, { recursive: true }).sort()) {
    const parts = file.split(sep);
    if (parts.at(-1) !== 'index.html' || ['_next', 'design-system', '_not-found'].includes(parts[0])) continue;
    const path = parts.length === 1 ? '/' : `/${parts.slice(0, -1).join('/')}/`;
    const route = routeOf(path);
    if (!pages.has(route)) pages.set(route, path);
  }
  return [...pages.values()];
}

/** The route of an app address, from the page files, so that a new page is picked up without editing this list. */
function appRoutes() {
  const root = join(web, 'app/src/app');
  const patterns = readdirSync(root, { recursive: true })
    .filter((f) => f.endsWith(`${sep}page.tsx`))
    .map((f) => relative(root, join(root, f, '..')).split(sep).filter((s) => !s.startsWith('(')))
    .sort((a, b) => a.filter((s) => s.startsWith('[')).length - b.filter((s) => s.startsWith('[')).length);
  return (path) => {
    const parts = path.split('/').filter(Boolean);
    const hit = patterns.find((p) => p.length === parts.length && p.every((s, i) => s.startsWith('[') || s === parts[i]));
    return hit ? `/${hit.join('/')}` : path;
  };
}

const TARGETS = {
  async app() {
    const server = await serve(staticHandler(join(web, 'app/out')));
    const pages = exportedPages('app', appRoutes());
    const visits = LOCALES.flatMap((locale) => {
      const app = { locale, storage: { 'platform.locale.v1': locale }, skipLink: true };
      return [...pages.map((path) => ({ ...app, path })), ...FLOWS.map((flow) => ({ ...app, path: flow.path, flow }))];
    });
    return { server, visits };
  },
  async marketing() {
    const server = await serve(staticHandler(join(web, 'marketing/out')));
    // Articles of one kind share their template: one of each kind stands for the rest. Tools are each their own screen.
    const kind = (p) => p.replace(/^(\/(?:ar|en)\/(?:compare|countries|features|glossary|guides|modules|solutions)\/)[^/]+\/$/, '$1*');
    const pages = exportedPages('marketing', all ? (p) => p : kind).filter((p) => p !== '/');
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
    const link = (purpose) => `/${purpose}/${signToken(keys, { purpose, ref: SYNTHETIC_REFS[purpose], ttlSeconds: 3600 })}`;
    const paths = [link('pay'), link('unsubscribe'), link('accept'), '/store/sample', '/store/none', '/pay/broken'];
    const visits = LOCALES.flatMap((locale) => [
      ...paths.map((p) => ({ path: `${p}?lang=${locale}`, locale })),
      ...[link('unsubscribe'), link('accept')].map((p) => ({ path: `${p}?lang=${locale}`, locale, submit: true })),
    ]);
    return { server, visits };
  },
};

async function visit(browser, origin, v) {
  const found = [];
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
      if (direction.lang !== v.locale || (direction.dir || 'ltr') !== (v.locale === 'ar' ? 'rtl' : 'ltr')) found.push(`language: the page is ${direction.lang} ${direction.dir}, asked for ${v.locale}`);
      for (const check of checks) found.push(...(await check(page)).map((f) => `[${label}] ${f}`));
    } finally {
      await page.close();
    }
  };
  if (v.flow) {
    await on(DESKTOP, 'light', 'dialog', [(p) => axe(p, axeSource).then(() => dialog(p, v.flow))]);
    return found;
  }
  await on(DESKTOP, 'light', 'light', [(p) => axe(p, axeSource), (p) => keyboard(p, v), openers]);
  await on(DESKTOP, 'dark', 'dark', [(p) => axe(p, axeSource)]);
  await on(ZOOMED, 'light', '320px', [reflow, (p) => keyboard(p, v), openers]);
  return [...new Set(found)];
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
try {
  console.log(`Accessibility browser pass (QA-014), ${browser.version}`);
  await control(browser, axeSource);
  console.log('Control: every check fails on the broken page.');
  for (const name of names) {
    const { server, visits } = await TARGETS[name]();
    try {
      for (const v of part(visits, k, n)) {
        const address = `${name} ${v.locale} ${v.path.replace(/\/(pay|unsubscribe|accept)\/[\w.-]{20,}/, '/$1/<link>')}${v.submit ? ' (sent)' : ''}${v.flow ? ` (${v.flow.name})` : ''}`;
        if (only && !only.test(address)) continue;
        pages += 1;
        const found = await visit(browser, server.origin, v).catch((error) => [`the check itself failed: ${error.message}`]);
        const mine = found.filter((f) => !OPEN.some((o) => o.address.test(address) && o.finding.test(f)));
        known += found.length - mine.length;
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
console.log(`\n${pages} pages checked, ${failures} findings, ${known} listed as open in open.mjs.`);
process.exitCode = failures || !pages ? 1 : 0;
