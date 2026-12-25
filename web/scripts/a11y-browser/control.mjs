// QA-014: proof that the checks can fail. A page with one fault of each kind; a check that stays quiet stops the pass.
import { openPage, serve } from './cdp.mjs';
import { axe, keyboard, openers, reflow, screen } from './checks.mjs';
import { dialog } from './flows.mjs';

const BROKEN = `<!doctype html><html lang="en"><head><title>broken</title><style>
  .quiet:focus { outline: none }
  .wide { width: 900px }
  .cut { width: 60px; overflow: hidden; white-space: nowrap }
  .cover { position: fixed; inset: 0 0 auto 0; height: 80px; background: #fff; z-index: 1 }
  .faint { color: #ccc; background: #fff }
  .under { position: absolute; top: 20px; left: 8px }
</style></head><body>
  <div class="cover">cover<nav><a href="#">menu</a></nav></div><button class="under">under the cover</button>
  <div style="height:90px"></div>
  <button class="quiet" style="border:0;background:#eee">no ring</button>
  <button tabindex="3">jumps the queue</button>
  <div id="mouse" style="cursor:pointer" onclick="0">mouse only</div>
  <button aria-expanded="false" id="dead">opens nothing</button>
  <button aria-haspopup="true" aria-expanded="false" id="stuck" onclick="this.setAttribute('aria-expanded','true')">stuck open</button>
  <a href="#">in the popup</a>
  <p class="wide">A line that does not reflow.</p><p class="cut">A sentence that is cut off in its box.</p>
  <p class="faint">faint text</p>
</body></html>`;
const TRAP = `<!doctype html><html lang="en"><head><title>trap</title></head><body><a href="#main">skip</a><button id="a">a</button><button id="b">b</button><button>beyond</button><main id="main"></main>
<script>addEventListener('keydown', (e) => { if (e.key === 'Tab' && document.activeElement.id === 'b') { e.preventDefault(); document.getElementById('a').focus(); } });</script></body></html>`;

// Pages that are not the page asked for, and pages that must stay quiet.
const page = (main, script = '') => `<!doctype html><html lang="en"><head><title>x</title></head><body>${main}<script>${script}</script></body></html>`;
const PAGES = {
  '/empty': page('<main></main>'),
  // Drawn late, as on a slow runner: not empty.
  '/late': page('<main></main>', 'setTimeout(() => (document.querySelector("main").textContent = "text"), 1500)'),
  '/crashed': page('<main><p>text</p></main>', 'throw new TypeError("control")'),
  '/gone': page('<main><span hidden data-page-state="not-found"></span><p>Page not found</p></main>'),
  '/sheet': page('<main><iframe sandbox="" title="sheet" srcdoc="<p>a document</p>"></iframe><button>after</button></main>'),
  '/date': page('<main><label>Date <input type="date"></label><button>after</button></main>'),
  '/nothing-in-main': page('<header><a href="#main">skip</a><a href="#x">menu</a></header><main id="main" tabindex="-1"><p>No access.</p></main><a href="#y">footer</a>'),
};

const WANTED = [
  [/axe color-contrast/, 'axe'],
  [/positive tabindex/, 'tab order'],
  [/Tab goes back up/, 'going back up'],
  [/Enter does not open/, 'opener that does nothing'],
  [/empty page/, 'empty page'],
  [/crashed: TypeError/, 'crashed page'],
  [/not found/, '"not found" page'],
  [/dialog: control: it does not open/, 'confirm dialog'],
  [/focus not visible/, 'visible focus'],
  [/focus obscured/, 'obscured focus'],
  [/only the mouse/, 'mouse-only control'],
  [/reach: Tab never reaches button "beyond"/, 'unreached control'],
  [/trap:/, 'keyboard trap'],
  [/skip link/, 'skip link'],
  [/Escape does not close/, 'dialog closing'],
  [/the page scrolls sideways/, 'reflow'],
  [/cut off/, 'clipped text'],
];

const NO_DIALOG = { name: 'control', ready: [], opener: `document.getElementById('dead')` };

export async function control(browser, axeSource) {
  const server = await serve((path) => new Response(PAGES[path] ?? (path === '/trap' ? TRAP : BROKEN), { headers: { 'content-type': 'text/html' } }));
  const loud = [];
  const found = [];
  try {
    for (const [path, checks] of [
      ['/', [(p) => axe(p, axeSource), (p) => keyboard(p, { skipLink: true }), openers, reflow, (p) => dialog(p, NO_DIALOG)]],
      ['/empty', [screen]],
      ['/crashed', [screen]],
      ['/gone', [screen]],
      ['/trap', [(p) => keyboard(p, { skipLink: false })]],
    ]) {
      const page = await openPage(browser, { width: 320, height: 640, scheme: 'light' });
      try {
        await page.goto(server.origin + path);
        for (const check of checks) found.push(...(await check(page)));
      } finally {
        await page.close();
      }
    }
    for (const [path, skipLink] of [['/date', false], ['/sheet', false], ['/nothing-in-main', true]]) {
      const page = await openPage(browser, { width: 1280, height: 800, scheme: 'light' });
      try {
        await page.goto(server.origin + path);
        loud.push(...(await keyboard(page, { skipLink })).filter((f) => /trap|reach|skip link/.test(f)).map((f) => `${path}: ${f}`));
      } finally {
        await page.close();
      }
    }
    const late = await openPage(browser, { width: 1280, height: 800, scheme: 'light' });
    try {
      await late.goto(`${server.origin}/late`);
      loud.push(...(await screen(late)).map((f) => `/late: ${f}`));
    } finally {
      await late.close();
    }
  } finally {
    await server.close();
  }
  const quiet = WANTED.filter(([pattern]) => !found.some((f) => pattern.test(f))).map(([, name]) => name);
  if (loud.length) throw new Error(`Control failed: a fault was reported where there is none.\n${loud.join('\n')}`);
  if (quiet.length) throw new Error(`Control failed: no finding for ${quiet.join(', ')}.\n${found.join('\n')}`);
}
