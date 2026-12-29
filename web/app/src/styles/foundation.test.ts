// WEB-029: the design foundation defines each role once and keeps glass to a safe, solid-by-default material.
import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const read = (rel: string) => readFileSync(join(__dirname, rel), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const css = read('foundation.css');
const root = css.slice(0, css.indexOf('}'));
const tokens = readFileSync(join(__dirname, '../../../../docs/brand/tokens/tokens.css'), 'utf8');
const proposed = readFileSync(join(__dirname, '../../../../docs/brand/tokens/tokens.proposed.css'), 'utf8');

describe('design foundation', () => {
  it('defines every role once in :root', () => {
    const roles = [
      '--radius-md', '--radius-sm', '--radius-pill', '--hairline',
      '--text-strong-weight', '--text-label-size', '--text-label-weight', '--text-kpi-size', '--text-kpi-line', '--text-kpi-weight',
      '--text-display-fluid', '--text-h1-fluid', '--measure',
      '--control-sm', '--control-md', '--control-lg', '--icon-sm', '--icon-md', '--icon-lg', '--control-gap',
      '--page-max', '--page-pad', '--page-band', '--main-pad-block', '--glass-fill', '--glass-filter', '--glass-edge',
      '--bp-phone', '--bp-tablet', '--bp-laptop', '--bp-desktop',
    ];
    for (const r of roles) expect(root.split(`${r}:`)).toHaveLength(2);
  });
  it('builds on the token files: spacing steps, control heights, 14 px cards', () => {
    for (const s of ['--space-0_5: 4px', '--space-1: 8px', '--space-1_5: 12px', '--space-2: 16px', '--space-3: 24px', '--space-6: 48px']) expect(proposed).toContain(s);
    for (const s of ['--control-height-compact: 32px', '--control-height: 40px', '--control-height-touch: 48px']) expect(proposed).toContain(s);
    expect(tokens).toContain('--radius-card: 14px;');
    expect(tokens).toContain('--radius-control: 8px;');
  });
  it('uses only weights 400, 500, 600 and 700', () => {
    for (const m of css.matchAll(/weight:\s*(\d+)/g)) expect(['400', '500', '600', '700']).toContain(m[1]);
  });
  it('fluid type only for display and h1; body stays fixed', () => {
    expect([...css.matchAll(/(--[\w-]+):\s*clamp\(/g)].map((m) => m[1])).toEqual(['--text-display-fluid', '--text-h1-fluid']);
  });
  it('keeps glass solid unless backdrop-filter is supported, and solid again for reduced transparency', () => {
    expect(root).toContain('--glass-filter: none');
    expect(root).toContain('--glass-alpha: 100%');
    expect(css).toMatch(/@supports \(\(backdrop-filter: blur\(1px\)\) or \(-webkit-backdrop-filter: blur\(1px\)\)\)/);
    const reduced = css.slice(css.indexOf('@media (prefers-reduced-transparency: reduce), (prefers-contrast: more)'));
    expect(reduced).toContain('--glass-filter: none !important');
    expect(reduced).toContain('--glass-alpha: 100% !important');
  });
  it('has no shadows, gradients or decorative shapes', () => {
    expect(css).not.toMatch(/box-shadow|gradient\(|border-radius:\s*50%|glass-highlight/);
  });
  it('keeps muted text readable on glass: 88% fill, no per-theme alpha', () => {
    expect(css).toContain('--glass-alpha: 88%');
    expect(css.match(/--glass-alpha:/g)).toHaveLength(3); // solid default, the @supports value, the accessibility reset
  });
});

describe('shell chrome', () => {
  const shell = read('../components/shell/Shell.module.css');
  const block = (sel: string) => shell.match(new RegExp(`(?:^|\\n)${sel.replace(/[.[\]()]/g, '\\$&')} \\{([^}]*)\\}`))?.[1] ?? '';
  it('uses glass only on the top bar, side navigation and dock; popovers and panels are solid', () => {
    const withGlass = [...shell.matchAll(/(?:^|\n)([^\n{}]+) \{[^}]*backdrop-filter/g)].map((m) => m[1]);
    expect(withGlass).toEqual(['.topBar', '.navWrap', '.dock']);
    for (const sel of ['.popover', '.panel']) expect(block(sel)).toContain('background: var(--color-surface)');
  });
  it('has no decorative shadow: only the overlay token on popovers', () => {
    expect(shell).not.toContain('glass-highlight');
    expect([...shell.matchAll(/box-shadow:\s*([^;]+);/g)].map((m) => m[1])).toEqual(['var(--shadow-overlay)', 'var(--shadow-overlay)', 'var(--shadow-overlay)']) // popover, panel, expanded rail;
  });
  it('derives the nav offset from the same height as the top bar', () => {
    expect(shell).not.toContain('--topbar-height');
    expect(block('.topBar')).toContain('min-block-size: var(--shell-bar-height)');
    expect(block('.navInner')).toContain('var(--shell-bar-offset)'); // the bar height plus any extra safe area
    expect(block('.root')).toMatch(/--shell-bar-offset: calc\(var\(--shell-bar-height\)/);
  });
  const media = (q: string) => {
    const at = shell.indexOf(`@media ${q} {`);
    return at < 0 ? '' : shell.slice(at, shell.indexOf('\n}\n', at));
  };
  it('fits the language group, borders included, inside the 44px control footprint so the bar keeps its height', () => {
    const coarse = media('(pointer: coarse)');
    expect(coarse).toMatch(/\.lang \{[^}]*box-sizing: border-box[^}]*block-size: var\(--touch-target\)/);
    expect(coarse).toMatch(/\.langButton \{[^}]*min-block-size: calc\(var\(--touch-target\) - 2 \* var\(--border-width\)\)/);
    expect(coarse).toMatch(/\.langSwitchOne \{[^}]*min-block-size: var\(--touch-target\)/);
  });
  it('keeps the company name visible on phones: it never shrinks below a minimum width', () => {
    expect(block('.switchName')).toMatch(/min-inline-size: var\(--space-/);
    // Phones move the language into the account menu (shell.test), so the top bar keeps menu, company and account; the
    // base's one-button phone switch (.langPhone) therefore stays hidden at every width.
    expect(media('(max-width: 47.9375rem)')).toMatch(/\.topBar \{[^}]*gap: var\(--space-1\)/);
    expect(block('.langPhone')).toContain('display: none');
    expect(media('(max-width: 47.9375rem)')).not.toMatch(/\.langPhone \{/);
  });
  it('sizes the phone drawer from the shared bar offset, not the bar height plus the full safe area', () => {
    expect(media('(max-width: 47.9375rem)')).toMatch(/\.navWrap\[data-open='true'\] \{[^}]*padding-block-start: var\(--shell-bar-offset\)/);
  });
  it('styles the pending (aria-disabled) company trigger as inactive: no hover fill, default cursor', () => {
    expect(shell).toMatch(/\.switchButton:hover:not\(:disabled\):not\(\[aria-disabled='true'\]\),[^{]*\{[^}]*background: var\(--state-hover\)/);
    expect(shell).toMatch(/\.switchButton:disabled,\n\.switchButton\[aria-disabled='true'\] \{[^}]*cursor: default/);
  });
  it('offsets the sticky navigation by the safe area as the top bar does', () => {
    expect(block('.root')).toContain('--shell-bar-offset: calc(var(--shell-bar-height) + max(0px, var(--safe-block-start) - var(--space-1)))');
    expect(block('.navInner')).toContain('inset-block-start: var(--shell-bar-offset)');
    expect(block('.navInner')).toContain('block-size: calc(100dvh - var(--shell-bar-offset))');
  });
  it('describes glass as chrome only in the file header (popovers and panels are solid)', () => {
    const head = readFileSync(join(__dirname, '../components/shell/Shell.module.css'), 'utf8').split('\n')[0]!;
    expect(head).toMatch(/popovers and panels are solid/);
  });
  it('splits phone and tablet chrome at one point (no overlap at 768)', () => {
    expect(shell).not.toContain('48.0625rem');
    expect(shell).toContain('@media (max-width: 47.9375rem)');
    expect(shell).toContain('@media (min-width: 48rem)');
  });
});

describe('controls', () => {
  const button = read('../ui/Button.module.css');
  const control = read('../ui/control.module.css');
  it('maps the three button sizes to 32, 40 and 48 and pads the hit area on touch', () => {
    expect(button).toMatch(/\.root \{[^}]*--button-size: var\(--control-md\)/);
    expect(button).toMatch(/\.sm \{[^}]*--button-size: var\(--control-sm\)/);
    expect(button).toMatch(/\.lg \{[^}]*--button-size: var\(--control-lg\)/);
    expect(button).toMatch(/@media \(pointer: coarse\) \{\s*\.root::after/);
    expect(button).toContain('var(--touch-target)');
    expect(button).toContain('outline: var(--focus-ring-width) solid var(--color-primary)');
  });
  it('draws the ring around what can be pressed, and none around a title or line that only gets the reading place', () => {
    expect(css).toMatch(/:where\(\[tabindex='-1'\]\):focus-visible \{\s*outline: none;\s*\}/);
    expect(css).toMatch(
      /:where\(\[tabindex='-1'\]:is\(a, button, input, select, textarea, \[role='listbox'\]\)\):focus-visible \{\s*outline: var\(--focus-ring-width\) solid var\(--color-primary\);\s*outline-offset: var\(--focus-ring-offset\);/,
    );
    // The same on every page: no page draws a frame of its own around such a title or line.
    const src = join(__dirname, '..');
    const framed: string[] = [];
    let seen = 0;
    for (const file of (readdirSync(src, { recursive: true }) as string[]).filter((f) => f.endsWith('.tsx') && !f.includes('.test.'))) {
      const code = readFileSync(join(src, file), 'utf8');
      const sheets = new Map([...code.matchAll(/import (\w+) from '([^']+\.module\.css)'/g)].map((m) => [m[1], m[2]!]));
      for (const [tag] of code.matchAll(/<\w+\b(?:[^<>]|=>|<[^<>]*>)*?tabIndex=\{-1\}(?:[^<>]|=>)*>/g)) {
        if (/<(a|button|input|select|textarea)\b|role="listbox"/.test(tag)) continue;
        seen++;
        for (const [, sheet, name] of tag.matchAll(/\b(\w+)\.(\w+)\b/g)) {
          const at = sheets.get(sheet!);
          if (!at) continue;
          const rules = readFileSync(join(src, file, '..', at), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
          for (const [, selector, body] of rules.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
            if (new RegExp(`\\.${name}(?![\\w-])[^\\s,]*:focus`).test(selector!) && /outline:(?! *none)/.test(body!)) framed.push(`${file}: .${name}`);
          }
        }
      }
    }
    expect(seen).toBeGreaterThan(25);
    expect(framed).toEqual([]);
  });
  it('gives inputs the md height and the control radius', () => {
    expect(control).toContain('min-block-size: var(--control-md)');
    expect(control).toContain('border-radius: var(--radius-sm)');
  });
});
