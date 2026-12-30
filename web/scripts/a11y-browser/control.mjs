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
  <button aria-haspopup="true" aria-expanded="false" id="drops" onclick="this.setAttribute('aria-expanded','true')" onkeydown="if (event.key === 'Tab' && this.getAttribute('aria-expanded') === 'true') { event.preventDefault(); this.setAttribute('aria-expanded','false'); this.blur(); }">drops the focus</button>
  <a href="#">in the popup</a>
  <p class="wide">A line that does not reflow.</p><p class="cut">A sentence that is cut off in its box.</p>
  <p class="faint">faint text</p><input>
</body></html>`;
const TRAP = `<!doctype html><html lang="en"><head><title>trap</title></head><body><a href="#main">skip</a><button id="a">a</button><button id="b">b</button><button>beyond</button><main id="main"></main>
<script>addEventListener('keydown', (e) => { if (e.key === 'Tab' && document.activeElement.id === 'b') { e.preventDefault(); document.getElementById('a').focus(); } });</script></body></html>`;

// Pages that are not the page asked for, and pages that must stay quiet.
const page = (main, script = '') => `<!doctype html><html lang="en"><head><title>x</title></head><body>${main}<script>${script}</script></body></html>`;
/** A menu of two items behind the last control; it takes the focus in. `does` runs on Tab ("key") or when an item loses the focus. */
const menu = (on, does) => page('<main><button id="button" aria-haspopup="true" aria-expanded="false">menu</button><div id="items" hidden><button>one</button><button>two</button></div></main>', `
  const close = () => { items.hidden = true; button.setAttribute('aria-expanded', 'false'); };
  button.onclick = () => { items.hidden = false; button.setAttribute('aria-expanded', 'true'); items.firstChild.focus(); };
  items.addEventListener(${on === 'key' ? "'keydown', (event) => { if (event.key === 'Tab')" : "'focusout', () => {"} { ${does} } });`);
/** One page for each kind that must NOT count as checked, with what the screen check has to say about it. */
const marked = (state) => page(`<main><h1>Title</h1><span hidden data-page-state="${state}"></span><p>text</p></main>`);
export const NOT_A_PAGE = [
  ['blank', page('<main></main>'), /^empty page: the main area has no text/],
  ['no main area', page('<p>text</p>'), /^empty page: there is no main area/],
  ['not found', marked('not-found'), /^not found:/],
  ['crashed, uncaught', page('<main><p>text</p></main>', 'throw new TypeError("control")'), /^crashed: TypeError/],
  ['crashed, caught by the app', marked('error'), /^error screen:/],
  ['loading', page('<main><h1>Title</h1><span role="status" data-loading="true">Loading</span></main>'), /^loading:/],
  ['did not load', page('<main><h1>Title</h1><div role="alert"><span hidden data-page-state="error"></span>It did not load.</div></main>'), /^error screen:/],
  ['signed out', marked('signed-out'), /^signed out:/],
  ['sent elsewhere', page('<main><p>another page</p></main>', 'history.replaceState(null, "", "/elsewhere")'), /^redirected:/],
  ['deaf to its address', page('<main><h1>Overview</h1></main>'), /^other content:/, 'main form input'],
];

const PAGES = {
  ...Object.fromEntries(NOT_A_PAGE.map(([, html], i) => [`/not-a-page-${i}`, html])),
  // Drawn late, as on a slow runner: not empty.
  '/late': page('<main></main>', 'setTimeout(() => (document.querySelector("main").textContent = "text"), 1500)'),
  '/sheet': page('<main><iframe sandbox="" title="sheet" srcdoc="<p>a document</p>"></iframe><button>after</button></main>'),
  '/date': page('<main><label>Date <input type="date"></label><button>after</button></main>'),
  // Tab after the last control leaves the page: the focus is not lost.
  '/last': page('<main><button>before</button><button aria-haspopup="true" aria-expanded="false" onclick="this.setAttribute(\'aria-expanded\',\'true\')" onblur="this.setAttribute(\'aria-expanded\',\'false\')">last</button></main>'),
  // A popup that closes on Tab before the focus moves in: what followed the opener is gone by then.
  '/drops-last': page('<main><button aria-haspopup="true" aria-expanded="false" onclick="this.setAttribute(\'aria-expanded\',\'true\'); document.getElementById(\'pop\').hidden = false" onkeydown="if (event.key === \'Tab\' && this.getAttribute(\'aria-expanded\') === \'true\') { event.preventDefault(); this.setAttribute(\'aria-expanded\',\'false\'); document.getElementById(\'pop\').hidden = true; this.blur(); }">last</button><div id="pop" hidden><a href="#">in the popup</a></div></main>'),
  // A menu at the end of the page. On Tab it closes and gives the focus back to its button, and Tab leaves from there; or
  // it closes on losing the focus and takes the item Tab was going to with it; or its script takes the Tab and drops the focus.
  '/menu-last': menu('key', 'close(); button.focus();'),
  '/menu-last-blur': menu('blur', 'close();'),
  '/menu-last-taken': menu('key', 'event.preventDefault(); close(); document.activeElement.blur();'),
  // The focus is dropped as the popup opens, and Tab closes it before it can be reached.
  '/drops-on-open': page('<main><button id="button" aria-haspopup="true" aria-expanded="false">menu</button><button id="item" hidden>in the popup</button></main>', "button.onclick = () => { item.hidden = false; button.setAttribute('aria-expanded', 'true'); button.blur(); }; item.onfocus = () => { item.hidden = true; button.setAttribute('aria-expanded', 'false'); };"),
  // The popup took the focus in, onto the last stop of the page: Tab rightly leaves.
  '/last-in-popup': page('<main><button aria-haspopup="true" aria-expanded="false" onclick="this.setAttribute(\'aria-expanded\',\'true\'); const a = document.getElementById(\'in\'); a.hidden = false; a.focus()">opens</button><button id="in" hidden onblur="this.hidden = true; document.querySelector(\'[aria-haspopup]\').setAttribute(\'aria-expanded\',\'false\')">in the popup</button></main>'),
  // A select and a field that are on the screen but wholly behind a box at its foot.
  '/under-foot': page('<main><div style="position:absolute;top:520px"><select aria-label="covered select"><option>All</option></select> <input aria-label="covered field"></div><div style="position:fixed;inset:auto 0 0 0;height:160px;background:#fff">box</div></main>'),
  // The skip link is the first stop and points at the main area, but using it moves nothing: the next stop is the menu.
  '/skip-goes-nowhere': page('<header><a id="skip" href="#main">skip</a><a href="#x">menu</a></header><main id="main"><button>in the page</button></main>', 'skip.onclick = (event) => event.preventDefault();'),
  '/nothing-in-main': page('<header><a href="#main">skip</a><a href="#x">menu</a></header><main id="main" tabindex="-1"><p>No access.</p></main><a href="#y">footer</a>'),
};

const WANTED = [
  [/axe color-contrast/, 'axe'],
  [/axe label:/, 'missing label'],
  [/positive tabindex/, 'tab order'],
  [/Tab goes back up/, 'going back up'],
  [/Enter does not open/, 'opener that does nothing'],
  [/dialog: control: it does not open/, 'confirm dialog'],
  [/focus not visible/, 'visible focus'],
  [/focus obscured/, 'obscured focus'],
  [/only the mouse/, 'mouse-only control'],
  [/reach: Tab never reaches button "beyond"/, 'unreached control'],
  [/trap:/, 'keyboard trap'],
  [/skip link: the first Tab stop/, 'skip link'],
  [/Escape does not close/, 'dialog closing'],
  [/drops focus to the page/, 'focus dropped on leaving'],
  [/the page scrolls sideways/, 'reflow'],
  [/cut off/, 'clipped text'],
];

const NO_DIALOG = { name: 'control', ready: [], opener: `document.getElementById('dead')` };

/** A sound confirm dialog, or one with a single fault: it takes the focus in, wraps Tab, closes on Escape, gives the focus back. */
const confirm = ({ opens = 'yes.focus()', tab = 'event.preventDefault(); (document.activeElement === yes ? no : yes).focus()', escape = 'box.replaceChildren(); start.focus()', text = '' } = {}) => page(
  `<main><p>text</p><button id="start">Import</button><button>beside it</button><div id="box"></div></main>`, `
  start.onclick = () => { box.innerHTML = '<div role="dialog" aria-modal="true" aria-label="Import?"><p style="${text}">One row.</p><button id="yes">Yes</button><button id="no">No</button></div>'; ${opens}; };
  addEventListener('keydown', (event) => { if (!box.firstChild) return; if (event.key === 'Tab') { ${tab}; } if (event.key === 'Escape') { ${escape}; } });`);
/** For each condition of the dialog check, a page on which only that one is broken, with the one finding it must give. */
const DIALOGS = [
  ['sound', confirm(), null],
  ['not opened with the focus inside', confirm({ opens: '' }), /it does not open with the focus inside$/],
  ['Tab leaves', confirm({ tab: '' }), /Tab leaves it$/],
  ['Escape does nothing', confirm({ escape: '' }), /Escape does not close it$/],
  ['focus not given back', confirm({ escape: 'box.replaceChildren(); start.nextSibling.focus()' }), /closing it leaves focus on button "beside it"$/],
  ['no button to open it', confirm().replace('id="start"', 'id="start" disabled'), /the button that opens it was not found or is off$/],
  ['faint text inside', confirm({ text: 'color:#ccc;background:#fff' }), /axe color-contrast/],
];
const CONFIRM = { name: 'control', ready: [], opener: `document.getElementById('start')` };

export async function control(browser, axeSource) {
  const pages = { ...PAGES, ...Object.fromEntries(DIALOGS.map(([, html], i) => [`/dialog-${i}`, html])) };
  const server = await serve((path) => new Response(pages[path] ?? (path === '/trap' ? TRAP : BROKEN), { headers: { 'content-type': 'text/html' } }));
  const loud = [];
  const found = [];
  try {
    for (const [path, checks] of [
      ['/', [(p) => axe(p, axeSource), (p) => keyboard(p, { skipLink: true }), openers, reflow, (p) => dialog(p, NO_DIALOG)]],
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
    for (const [i, [name, , says, shows]] of NOT_A_PAGE.entries()) {
      const page = await openPage(browser, { width: 1280, height: 800, scheme: 'light' });
      try {
        await page.goto(`${server.origin}/not-a-page-${i}`);
        const said = await screen(page, { expectPath: `/not-a-page-${i}`, shows });
        if (!said.some((f) => says.test(f))) throw new Error(`Control failed: a page that is "${name}" counted as checked (${said.join('; ') || 'no finding'}).`);
      } finally {
        await page.close();
      }
    }
    for (const [path, skipLink] of [['/date', false], ['/sheet', false], ['/last', false], ['/nothing-in-main', true]]) {
      const page = await openPage(browser, { width: 1280, height: 800, scheme: 'light' });
      try {
        await page.goto(server.origin + path);
        loud.push(...(await keyboard(page, { skipLink })).filter((f) => /trap|reach|skip link/.test(f)).map((f) => `${path}: ${f}`));
        loud.push(...(await openers(page)).map((f) => `${path}: ${f}`));
      } finally {
        await page.close();
      }
    }
    for (const [path, check, says] of [
      ['/drops-last', openers, [/drops focus to the page/]],
      ['/under-foot', (p) => keyboard(p, { skipLink: false }), [/focus obscured: select/, /focus obscured: input/]],
      ['/skip-goes-nowhere', (p) => keyboard(p, { skipLink: true }), [/skip link: after using it, the next Tab stop is outside/]],
      ['/drops-on-open', openers, [/drops focus to the page/]],
      ['/last-in-popup', openers, []],
      ['/menu-last', openers, []],
      ['/menu-last-blur', openers, [/drops focus to the page/]],
      ['/menu-last-taken', openers, [/drops focus to the page/]],
    ]) {
      const page = await openPage(browser, { width: 360, height: 640, scheme: 'light' });
      try {
        await page.goto(server.origin + path);
        const said = await check(page);
        for (const pattern of says) if (!said.some((f) => pattern.test(f))) throw new Error(`Control failed: no finding ${pattern} on ${path} (${said.join('; ') || 'none'}).`);
        if (!says.length) loud.push(...said.map((f) => `${path}: ${f}`));
      } finally {
        await page.close();
      }
    }
    for (const [i, [name, , says]] of DIALOGS.entries()) {
      const page = await openPage(browser, { width: 1280, height: 800, scheme: 'light' });
      try {
        await page.goto(`${server.origin}/dialog-${i}`);
        const said = [...(await screen(page)), ...(await dialog(page, CONFIRM, (open) => axe(open, axeSource)))];
        // Exactly the one fault: a second finding would hide that the one meant here had gone quiet.
        if (says ? said.length !== 1 || !says.test(said[0]) : said.length) throw new Error(`Control failed: the confirm dialog "${name}" gave: ${said.join('; ') || 'no finding'}.`);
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
