// QA-014 browser pass: the two markup fixes it asked for, checkable without a browser. The layout fixes (reflow, focus
// not obscured, contrast) are held by the pass itself: web/scripts/a11y-browser/run.mjs, run by the Web check.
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
