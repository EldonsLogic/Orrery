// QA-014 browser pass: the two markup fixes it asked for, checkable without a browser. The layout fixes (reflow, focus
// not obscured, contrast) are held by the pass itself: web/scripts/a11y-browser/run.mjs, run by the Web check.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { Providers } from '../components/Providers';
import { ConsoleProvider } from '../components/console/ConsoleProvider';
import { ConsoleShell } from '../components/console/ConsoleShell';
import { AppShell } from '../components/shell/AppShell';
import { SessionProvider } from '../components/shell/SessionProvider';
import { FIXTURE_NOW } from '../console/fixture';

describe('browser pass fixes (QA-014)', () => {
  it('the staff console starts with a skip link to its main area (2.4.1)', () => {
    const claims = { realm: 'staff' as const, staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    const out = renderToString(
      <Providers>
        <ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}>
          <ConsoleShell>x</ConsoleShell>
        </ConsoleProvider>
      </Providers>,
    );
    expect(out).toMatch(/^[\s\S]*?<a href="#main"/);
    expect(out.indexOf('href="#main"')).toBeLessThan(out.indexOf('<header'));
  });

  it('the workspace letter is drawn and not written, so the visible name is the company name (2.5.3)', () => {
    const out = renderToString(
      <Providers>
        <SessionProvider>
          <AppShell>x</AppShell>
        </SessionProvider>
      </Providers>,
    );
    const button = /<button[^>]*aria-haspopup="listbox"[^>]*>([\s\S]*?)<\/button>/.exec(out)![1]!;
    expect(button).toMatch(/data-initial="\S"/);
    expect(button.replace(/<[^>]*>/g, '').trim()).toBe('Sample Trading Co');
  });
});

describe('browser pass fixes held in the style sheets (QA-014)', () => {
  const css = (file: string) => readFileSync(join(__dirname, '..', 'components', file), 'utf8');
  const shell = css('shell/Shell.module.css');

  it('room under the sticky bar is one margin on controls, which a component with its own margin replaces (2.4.11)', () => {
    expect(shell).not.toMatch(/scroll-padding-block(-start)?\s*:[^;]*touch-target\) \+ var\(--space-3\)\) calc/);
    expect(shell).toMatch(/:where\(\.root\) :where\([^)]*a\[href\][^)]*\)\s*{\s*scroll-margin-block-start/);
  });

  it('the rail scrolls on a short screen, so no link is left below it, and a bar that scrolls away leaves no gap', () => {
    expect(shell).toMatch(/and \(max-height: 60rem\)\s*{[^@]*\.root \.navInner\s*{\s*overflow-y: auto/);
    expect(shell).toMatch(/\(max-height: 30rem\)\s*{[\s\S]{0,400}?\.root \.navInner\s*{\s*inset-block-start: 0;\s*block-size: 100dvh/);
  });

  it('the box on the demo files page leaves room for the select above the rows too (2.4.11)', () => {
    expect(css('samples/Samples.module.css')).toMatch(/\.choose select,\s*\.ask,\s*\.stopped\s*{\s*scroll-margin-block-end: 12rem/);
  });

  it('the date grid only narrows where seven full days no longer fit', () => {
    expect(css('../ui/DatePicker.module.css')).toContain('@media (max-width: 23rem)');
  });
});
