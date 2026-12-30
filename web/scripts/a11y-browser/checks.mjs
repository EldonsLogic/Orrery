// QA-014: what is checked on one page. Every finding is a plain sentence that starts with its kind.
import { install } from './in-page.mjs';
import { screenFindings } from './verdict.mjs';

const INSTALL = `window.qa014 = (${install.toString()})(); true`;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Tab through the whole page: reach, visible focus, not hidden behind anything, no trap, order. */
export async function keyboard(page, { skipLink }) {
  const found = [];
  await page.evaluate(INSTALL);
  const { tabbable, positive } = await page.evaluate('qa014.remember()');
  for (const who of positive) found.push(`order: positive tabindex on ${who}`);
  let stops = 0;
  let ended = false;
  for (let i = 0; i < tabbable * 3 + 40; i += 1) {
    await page.press('Tab');
    const s = await page.evaluate('qa014.stop()');
    if (s.end || s.again) {
      ended = Boolean(s.end || s.wrapped);
      break;
    }
    if (s.within) continue;
    stops += 1;
    await page.evaluate('qa014.frames()');
    if (s.hidden) found.push(`focus not visible: ${s.who} is off the screen or has no size`);
    else if (s.obscured) found.push(`focus obscured: ${s.who} is behind ${s.cover}`);
    if (s.noRing) found.push(`focus not visible: ${s.who} looks the same with and without focus`);
    if (s.backwards) found.push(`order: Tab goes back up the page to ${s.who}`);
  }
  const { unreached, mouseOnly } = await page.evaluate('qa014.missed()');
  if (!ended) found.push(`trap: Tab never leaves the page after ${stops} stops`);
  for (const who of unreached) found.push(`reach: Tab never reaches ${who}`);
  for (const who of mouseOnly) found.push(`reach: only the mouse can use ${who}`);
  if (skipLink) found.push(...(await skip(page)));
  return found;
}

/** The first Tab is the skip link, and using it moves focus into the main area. Call on a freshly loaded page. */
async function skip(page) {
  if (!(await page.evaluate('qa014.repeatedBlock()'))) return [];
  await page.evaluate('history.replaceState(null, "", location.pathname + location.search); document.activeElement?.blur(); document.querySelectorAll("[data-qa014-seen]").forEach((e) => { e.removeAttribute("data-qa014-seen"); e.removeAttribute("data-qa014-first"); }); window.getSelection().removeAllRanges(); document.body.tabIndex = -1; document.body.focus(); document.body.removeAttribute("tabindex"); scrollTo(0, 0)');
  await page.press('Tab');
  const first = await page.evaluate('({ main: document.activeElement?.getAttribute("href") === "#main" && document.querySelectorAll("#main").length === 1, who: qa014.describe(document.activeElement) })');
  if (!first.main) return [`skip link: the first Tab stop is ${first.who}, not a link to the one #main`];
  await page.press('Enter');
  await sleep(50);
  // With nothing to focus in the main area, the next stop is rightly beyond it.
  if (!(await page.evaluate('qa014.mainHasControls()'))) return [];
  await page.press('Tab');
  const inside = await page.evaluate('!document.activeElement || document.activeElement === document.body || Boolean(document.getElementById("main").contains(document.activeElement))');
  return inside ? [] : ['skip link: after using it, the next Tab stop is outside the main area'];
}

/**
 * Every opener works with Enter. After one Tab, either the thing has closed by itself (focus moved on) or it closes again:
 * a popup with Escape, a plain disclosure with Escape or its own button. Focus is never dropped to the page.
 */
export async function openers(page) {
  const found = [];
  await page.evaluate(INSTALL);
  const list = await page.evaluate('qa014.openers()');
  for (const [i, who] of list.entries()) {
    const at = () => page.evaluate(`qa014.opener(${i}, false)`);
    const before = await page.evaluate(`qa014.opener(${i}, true)`);
    if (before.gone || !before.focused) continue;
    await page.press('Enter');
    await sleep(120);
    let now = await at();
    if (now.gone) continue;
    if (now.expanded !== 'true' && !(now.dialog && !before.dialog)) {
      found.push(`dialog: Enter does not open ${who}`);
      continue;
    }
    await page.press('Tab');
    await sleep(80);
    now = await at();
    if (now.expanded !== 'true') {
      // Behind the last control of the page, Tab rightly leaves the page.
      if (now.lost && !now.leaves) found.push(`dialog: leaving ${who} drops focus to the page`);
      continue;
    }
    await page.press('Escape');
    await sleep(120);
    now = await at();
    if (now.expanded === 'true') {
      if (now.popup) found.push(`dialog: Escape does not close ${who}`);
      else {
        await page.evaluate(`qa014.opener(${i}, true)`);
        await page.press('Enter');
        await sleep(120);
        if ((await at()).expanded === 'true') found.push(`dialog: neither Escape nor its button closes ${who}`);
      }
    } else if (!now.focused) found.push(`dialog: closing ${who} leaves focus on ${now.now}`);
  }
  return found;
}

export async function screen(page, expect = {}) {
  await page.evaluate(INSTALL);
  // A slow machine can be quiet before the client has drawn the page: "empty" and "loading" are judged only after five more seconds.
  let seen = await page.evaluate('qa014.screen()');
  const unsettled = () => seen.screen === 'loading' || (!seen.screen && !(seen.main && seen.text));
  for (let waited = 0; waited < 5000 && unsettled() && !page.thrown.length; waited += 200) {
    await sleep(200);
    seen = await page.evaluate('qa014.screen()');
  }
  const shows = expect.shows && (await page.evaluate(`Boolean(document.querySelector(${JSON.stringify(expect.shows)}))`));
  return screenFindings({ ...seen, shows, thrown: page.thrown }, expect);
}

export async function reflow(page) {
  await page.evaluate(INSTALL);
  return (await page.evaluate('qa014.reflow()')).map((f) => `reflow: ${f}`);
}

/** axe in a real browser: the WCAG A and AA rules up to 2.2, with colour contrast and target size. */
export async function axe(page, source, undecided = () => {}) {
  await page.evaluate(INSTALL); // stills animations, so that colours are measured where they end up
  await page.evaluate(`${source}; true`);
  const result = await page.evaluate(`axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] } })
    .then((r) => ({ undecided: r.incomplete.reduce((sum, v) => sum + v.nodes.length, 0), violations: r.violations.map((v) => ({ id: v.id, help: v.help, nodes: v.nodes.map((n) => n.target.join(' ') + ((n.any[0]?.data?.contrastRatio) ? ' ' + n.any[0].data.contrastRatio + ':1' : '')) })) }))`);
  undecided(result.undecided);
  return result.violations.flatMap((v) => v.nodes.slice(0, 6).map((n) => `axe ${v.id}: ${n} (${v.help})`));
}
