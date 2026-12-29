// QA-014 A-12: WCAG 2.x contrast of the colour pairs used in web/app CSS modules, in light and dark.
// Reads docs/brand/tokens/tokens.css directly (read only; the web copy is gitignored and absent on a clean checkout). Colours are resolved with sRGB alpha blending, matching color-mix(in srgb, ...).
// WCAG 2.2 SC 1.4.3 (4.5:1 text, 3:1 large text) and SC 1.4.11 (3:1 UI borders, focus rings, graphics). Accessed 2026-11-21.
// https://www.w3.org/TR/WCAG22/#contrast-minimum  https://www.w3.org/TR/WCAG22/#non-text-contrast
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { mix, ratio } from './contrast.mjs';

export { mix, ratio };

const tokensFile = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'docs', 'brand', 'tokens', 'tokens.css');
const proposedFile = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'docs', 'brand', 'tokens', 'tokens.proposed.css');
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'app', 'src');

export function readThemes(css, proposedCss = '') {
  const grab = (re, text = css) => {
    const m = text.match(re);
    if (!m) throw new Error(`token block not found: ${re}`);
    const colours = [...m[1].matchAll(/--(color-[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})/g)].map((x) => [x[1], x[2]]);
    // The state layers (hover, selected) are rgba() tints: kept as [colour, alpha], laid over a base with tint().
    const states = [...m[1].matchAll(/--(state-[a-z]+):\s*rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)/g)].map((x) => [x[1], [`#${x.slice(2, 5).map((n) => Number(n).toString(16).padStart(2, '0')).join('')}`, Number(x[5])]]);
    return Object.fromEntries([...colours, ...states]);
  };
  const light = grab(/:root\s*\{([^}]*)\}/);
  const dark = grab(/:root\[data-theme="dark"\]\s*\{([^}]*)\}/);
  if (proposedCss) {
    // The accepted v1.1 layer (hover, pressed and label tokens), loaded after tokens.css by the app.
    Object.assign(light, grab(/:root\s*\{([^}]*)\}/, proposedCss));
    Object.assign(dark, grab(/:root\[data-theme="dark"\]\s*\{([^}]*)\}/, proposedCss));
  }
  return { light, dark };
}

const N = 4.5, UI = 3;

// Compact table: fg and bg are functions of the theme tokens c (keys without the 'color-' prefix).
const P = [];
const add = (id, label, file, snippet, fg, bg, min) => P.push({ id, label, file, snippet, fg, bg, min });
const S = (c) => c.surface, B = (c) => c.background;
const dimOn = (p, base) => (c) => mix(c.text, p, base(c));
const tint = (state, base) => (c) => mix(...c[state], base(c));
for (const [bn, base] of [['surface', S], ['background', B]]) {
  add(`text/${bn}`, `text on ${bn}`, 'ui/Card.module.css', 'color: var(--color-text)', (c) => c.text, base, N);
  add(`secondary70/${bn}`, `text 70% on ${bn} (helper, meta, placeholder)`, 'ui/Field.module.css', 'var(--color-text) 70%', dimOn(0.7, base), base, N);
  add(`secondary75/${bn}`, `text 75% on ${bn} (pack publishing)`, 'components/packpublish/PackPublish.module.css', 'var(--color-text) 75%', dimOn(0.75, base), base, N);
  add(`primary-link/${bn}`, `primary text on ${bn} (links)`, 'components/auth/Auth.module.css', 'color: var(--color-primary)', (c) => c.primary, base, N);
  add(`danger/${bn}`, `danger text on ${bn}`, 'ui/Field.module.css', 'color: var(--color-danger)', (c) => c.danger, base, N);
  add(`focus-primary/${bn}`, `focus ring (primary) on ${bn}`, 'ui/control.module.css', 'solid var(--color-primary)', (c) => c.primary, base, UI);
  add(`focus-danger/${bn}`, `focus ring (danger) on ${bn}`, 'ui/Checkbox.module.css', 'solid var(--color-danger)', (c) => c.danger, base, UI);
  add(`border50/${bn}`, `control border (text 50%) on ${bn}`, 'ui/control.module.css', 'var(--color-text) 50%', dimOn(0.5, base), base, UI);
}
// Glass chrome (top bar, side navigation, dock): the fill is --glass-alpha of the surface over whatever scrolls beneath, so the
// worst case is a white or a black backdrop. WCAG 2.2 SC 1.4.3. The alpha is read from foundation.css so a change is re-checked.
const glassAlpha = Number(fs.readFileSync(path.join(root, 'styles', 'foundation.css'), 'utf8').match(/@supports[\s\S]*?--glass-alpha:\s*(\d+)%/)[1]) / 100;
// The page band's primary share is read from foundation.css too, so tinted glass is re-checked when the band changes.
const bandShare = Number(fs.readFileSync(path.join(root, 'styles', 'foundation.css'), 'utf8').match(/--page-band:\s*color-mix\(in srgb, var\(--color-primary\) (\d+)%/)[1]) / 100;
const pageBand = (c) => mix(c.primary, bandShare, c.background);
for (const [bn, backdrop] of [['white', '#ffffff'], ['black', '#000000']]) {
  const glass = (c) => mix(c.surface, glassAlpha, backdrop);
  add(`glass-text/${bn}`, `text on glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', 'var(--glass-fill)', (c) => c.text, glass, N);
  add(`glass-muted/${bn}`, `muted text (nav heading, footer label, language) on glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', 'color: var(--color-text-muted)', (c) => c['text-muted'], glass, N);
  add(`glass-placeholder/${bn}`, `Ask Seshna placeholder (muted) on glass over a ${bn} backdrop`, 'components/home/Home.module.css', 'var(--glass-fill)', (c) => c['text-muted'], glass, N);
  add(`glass-composer/${bn}`, `chat composer placeholder (muted) on glass over a ${bn} backdrop`, 'components/chat/Chat.module.css', 'var(--glass-fill)', (c) => c['text-muted'], glass, N);
  // Side navigation sits on --glass-fill-tinted (the page band over the backdrop); the chat mode switch tints text 6% over the composer glass.
  const tinted = (c) => mix(pageBand(c), glassAlpha, backdrop);
  add(`glass-tinted-text/${bn}`, `text on tinted glass (side navigation) over a ${bn} backdrop`, 'components/shell/Shell.module.css', 'var(--glass-fill-tinted)', (c) => c.text, tinted, N);
  add(`glass-tinted-muted/${bn}`, `muted text (nav heading, footer label) on tinted glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', 'var(--glass-fill-tinted)', (c) => c['text-muted'], tinted, N);
  add(`glass-modes-muted/${bn}`, `chat mode option (muted) on the 6% text tint over glass over a ${bn} backdrop`, 'components/chat/Chat.module.css', 'var(--color-text) 6%, transparent', (c) => c['text-muted'], (c) => mix(c.text, 0.06, glass(c)), N);
  add(`glass-icon/${bn}`, `muted icon (nav icon, chevron) on glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', '.navIcon', (c) => c['text-muted'], glass, UI);
  add(`glass-on-primary-nav/${bn}`, `current nav link text on 14% primary tint over glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', 'var(--color-primary) 14%', (c) => c.text, (c) => mix(c.primary, 0.14, glass(c)), N);
  // WCAG 2.2 SC 1.4.11: the current item's icon and its start-edge indicator are primary graphics on that same tint.
  add(`glass-current-nav-icon/${bn}`, `current nav icon and indicator (primary) on 14% primary tint over glass over a ${bn} backdrop`, 'components/shell/Shell.module.css', ".navLink[aria-current='page'] .navIcon", (c) => c.primary, (c) => mix(c.primary, 0.14, glass(c)), UI);
}
for (const [bn, base] of [['surface', S], ['background', B]]) {
  add(`stage-upcoming/${bn}`, `upcoming build-stage name (muted text) on ${bn}`, 'components/marks/Marks.module.css', 'color: var(--color-text-muted)', (c) => c['text-muted'], base, N);
}
// The upcoming stage's mark (primary) is dimmed to 70% on the page band (bandShare above, read from foundation.css); SC 1.4.11 graphic.
add('stage-upcoming-mark/band', 'upcoming build-stage mark (primary at 70%) on the page band', 'components/marks/Marks.module.css', 'opacity: 0.7', (c) => mix(c.primary, 0.7, pageBand(c)), pageBand, UI);
// Component requests: muted text (the code and the notes) on a card, on the page, and on the tints of a list item, which lie on the page.
for (const [on, bg, snippet] of [
  ['surface', S, 'color: var(--color-text-muted)'],
  ['background', B, 'color: var(--color-text-muted)'],
  ['hover', tint('state-hover', B), 'background: var(--state-hover)'],
  ['selected', tint('state-selected', B), 'background: var(--state-selected)'],
]) add(`request-muted/${on}`, `component request: muted text on ${on}`, 'components/factory/Factory.module.css', snippet, (c) => c['text-muted'], bg, N);
add('request-open-edge', 'component request: start edge of the open item (primary) on its tint', 'components/factory/Factory.module.css', 'border-inline-start-width: var(--space-0_5)', (c) => c.primary, tint('state-selected', B), UI);
add('muted/surface', 'muted text on surface (popover, panel, footer)', 'components/shell/Shell.module.css', 'color: var(--color-text-muted)', (c) => c['text-muted'], S, N);
add('border-control/surface', 'control border (select, active language) on surface', 'components/shell/Shell.module.css', 'var(--color-border-control)', (c) => c['border-control'], S, UI);
add('option-active-ring/hover', 'active option ring (primary) on hover tint over surface', 'components/shell/Shell.module.css', ".option[data-active='true']", (c) => c.primary, (c) => mix(c.text, 0.06, c.surface), UI);
add('console-realm', 'staff realm strip: background on text, and its note at opacity .8', 'components/console/Console.module.css', 'opacity: 0.8', (c) => mix(c.background, 0.8, c.text), (c) => c.text, N);
// One on-primary definition: the weaker of the two labels used on primary (primary-label on buttons; background on user bubble, skip link, badges), so both must pass.
const onPrimary = (c) => [c['primary-label'], c.background].reduce((a, b) => (ratio(a, c.primary) <= ratio(b, c.primary) ? a : b));
add('on-primary', 'label on primary: primary-label (button) and background (user bubble, skip link, badge), the weaker of the two', 'ui/Button.module.css', 'color: var(--color-primary-label)', onPrimary, (c) => c.primary, N);
add('on-danger', 'background on danger button', 'ui/Button.module.css', 'color: var(--color-background)', (c) => c.background, (c) => c.danger, N);
add('on-primary-hover', 'primary label on primary hover', 'ui/Button.module.css', 'background: var(--color-primary-hover)', (c) => c['primary-label'], (c) => c['primary-hover'], N);
add('on-primary-active', 'primary label on primary pressed', 'ui/Button.module.css', 'background: var(--color-primary-pressed)', (c) => c['primary-label'], (c) => c['primary-pressed'], N);
add('on-danger-hover', 'background on danger hover', 'ui/Button.module.css', 'var(--color-danger) 88%', (c) => c.background, (c) => mix(c.danger, 0.88, c.text), N);
add('on-danger-active', 'background on danger active', 'ui/Button.module.css', 'var(--color-danger) 76%', (c) => c.background, (c) => mix(c.danger, 0.76, c.text), N);
add('ghost-hover', 'primary ghost text on 20% primary tint (active) over background', 'ui/Button.module.css', 'var(--color-primary) 20%', (c) => c.primary, (c) => mix(c.primary, 0.2, c.background), N);
add('ghost-hover-surface', 'primary ghost text on 20% primary tint over surface', 'ui/Button.module.css', 'var(--color-primary) 20%', (c) => c.primary, (c) => mix(c.primary, 0.2, c.surface), N);
add('secondary-hover', 'text on secondary button active (84% surface, 16% text)', 'ui/Button.module.css', 'var(--color-surface) 84%', (c) => c.text, (c) => mix(c.surface, 0.84, c.text), N);
add('nav-active', 'text on nav link tint (14% primary) over surface', 'components/shell/Shell.module.css', 'var(--color-primary) 14%', (c) => c.text, (c) => mix(c.primary, 0.14, c.surface), N);
add('user-pill', 'chat user turn: text on text 6% over background', 'components/chat/Chat.module.css', 'var(--color-text) 6%, var(--color-background)', (c) => c.text, (c) => mix(c.text, 0.06, c.background), N);
add('rail-tooltip', 'tablet rail tooltip: background on text', 'components/shell/Shell.module.css', 'background: var(--color-text)', (c) => c.background, (c) => c.text, N);
for (const tone of ['primary', 'success', 'warning', 'danger']) {
  add(`alert-text/${tone}`, `alert text on ${tone} tint over surface`, 'ui/Alert.module.css', 'color: var(--color-text)', (c) => c.text, (c) => mix(c[tone], 0.14, c.surface), N);
  add(`alert-icon/${tone}`, `alert icon (${tone}) on its tint over surface`, 'ui/Alert.module.css', 'color: var(--alert-tone)', (c) => c[tone], (c) => mix(c[tone], 0.14, c.surface), UI);
  add(`alert-border/${tone}`, `alert border (${tone}) on surface`, 'ui/Alert.module.css', 'border: 1px solid var(--alert-tone)', (c) => c[tone], S, UI);
  add(`badge-icon/${tone}`, `badge icon (${tone}) on its tint over surface`, 'ui/Badge.module.css', 'color: var(--badge-tone)', (c) => c[tone], (c) => mix(c[tone], 0.14, c.surface), UI);
  add(`badge-text/${tone}`, `badge text on ${tone} tint over surface`, 'ui/Badge.module.css', 'color: var(--color-text)', (c) => c.text, (c) => mix(c[tone], 0.14, c.surface), N);
}
add('blueprint-node-stroke', 'flow node stroke (text 50%) on surface', 'components/blueprint/Blueprint.module.css', 'var(--color-text) 50%', dimOn(0.5, S), S, UI);
add('blueprint-edge', 'flow edge (text 60%) on background', 'components/blueprint/Blueprint.module.css', 'var(--color-text) 60%', dimOn(0.6, B), B, UI);
add('blueprint-badge-text', 'flow step number (background) on primary', 'components/blueprint/Blueprint.module.css', 'fill: var(--color-background)', (c) => c.background, (c) => c.primary, N);
const DT = 'components/settings/documents/DocumentTemplatesScreen.module.css';
add('doc-region-name/surface', 'document preview region name (primary text, never the accent) on surface', DT, '.regionName { color: var(--color-primary); }', (c) => c.primary, S, N);
add('doc-table-head', 'document preview table header (accentOnDocuments): background on primary', DT, 'color: var(--color-background); }', (c) => c.background, (c) => c.primary, N);
add('doc-rule/surface', 'document preview top rule, logo outline and footer rule (primary graphic) on surface', DT, 'border-block-start: 4px solid var(--color-primary)', (c) => c.primary, S, UI);

export const PAIRS_ALL = P;

export function evaluate(themes) {
  const out = [];
  for (const mode of ['light', 'dark']) {
    const c = Object.fromEntries(Object.entries(themes[mode]).map(([k, v]) => [k.replace('color-', ''), v]));
    for (const p of P) out.push({ ...p, mode, ratio: ratio(p.fg(c), p.bg(c)) });
  }
  return out;
}

export const proposedCss = () => fs.readFileSync(proposedFile, 'utf8');
export const tokenCss = () => fs.readFileSync(tokensFile, 'utf8');
export const readSource = (file) => fs.readFileSync(path.join(root, file), 'utf8');

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const failed = evaluate(readThemes(tokenCss(), proposedCss())).filter((r) => r.ratio < r.min);
  for (const r of failed) console.error(`${r.mode} ${r.id} ${r.ratio.toFixed(2)} < ${r.min}`);
  if (failed.length) process.exit(1);
  console.log('check-contrast: ok');
}
