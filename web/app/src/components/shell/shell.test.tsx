// WEB-003: server-render the shell in rtl and ltr (same approach as ui/rtl.test.tsx; no jsdom).
import { describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import type { ReactElement } from 'react';
import { messages } from '../../i18n';
import { fixtureSession, type SessionState } from '../../lib/session';
import { Providers } from '../Providers';
import { AppShell } from './AppShell';
import { HomeView } from './HomeView';
import { SessionProvider } from './SessionProvider';
import { lockupMarkup } from './BrandLockup';
import { edgeIndex } from './WorkspaceSwitcher';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

// Providers starts in the default locale (Arabic) and reads the stored language only after mount.
const ar = messages.ar.shell;
const render = (node: ReactElement | null, initial?: SessionState) =>
  renderToString(
    <div dir="rtl">
      <Providers>
        <SessionProvider initial={initial}>
          <AppShell>{node}</AppShell>
        </SessionProvider>
      </Providers>
    </div>,
  );

describe('app shell (Arabic, rtl)', () => {
  it('has a skip link, one main landmark, a labelled nav and a workspace switcher', () => {
    const out = render(<HomeView />);
    expect(out).toContain('href="#main"');
    expect(out.match(/<main/g)).toHaveLength(1);
    expect(out).toContain(`aria-label="${ar.nav.label}"`);
    expect(out).toContain('Sample Trading Co');
    expect(out).toContain('(موقوفة)');
    expect(out).toContain('aria-expanded="false"');
    expect(out.startsWith('<div dir="rtl"')).toBe(true);
    for (const m of out.matchAll(/style="([^"]*)"/g)) expect(m[1]).not.toMatch(/(?:^|[;\s-])(?:left|right)\s*:|text-align|float/i);
  });
  it('names the user button with the initials it shows (WCAG 2.5.3)', () => {
    expect(render(<HomeView />)).toMatch(/<button[^>]*aria-label="[^"]*(\S{1,2}) \u2068[^"]*"[^>]*><span aria-hidden="true">\1<\/span>/);
  });
  it('shows only what the active roles allow', () => {
    expect(render(<HomeView />)).toContain('أوامر البيع');
    const none: SessionState =
      fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, roles: [] } } : fixtureSession;
    const out = render(<HomeView />, none);
    expect(out).not.toContain('أوامر البيع');
    expect(out).toContain(ar.home.emptyTitle);
  });
  it('links to the department and report screens only for roles that may see them (WEB-006, WEB-025)', () => {
    const out = render(<HomeView />);
    expect(out).toMatch(/href="\/departments\/sales\/?"/);
    expect(out).toMatch(/href="\/reports\/?"/);
    expect(out).toContain(`data-label="${ar.nav.departments}"`);
    expect(out).toContain(`data-label="${ar.nav.reports}"`);
    const none: SessionState =
      fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, roles: [] } } : fixtureSession;
    expect(render(<HomeView />, none)).not.toMatch(/href="\/(departments|reports)/);
  });
  it('links to users and roles only for a role that may open them (WEB-010)', () => {
    const as = (role: string): SessionState =>
      fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, roles: [role] } } : fixtureSession;
    const out = render(<HomeView />, as('owner'));
    expect(out).toMatch(/href="\/settings\/users\/?"/);
    expect(out).toContain(`data-label="${ar.nav.users}"`);
    for (const role of ['accountant', 'sales_rep', 'general_manager', 'warehouse_keeper', 'nobody']) {
      expect(render(<HomeView />, as(role))).not.toMatch(/href="\/settings\/users/);
    }
  });
  it('links everybody signed in to users and roles on the real port, where the server decides (WEB-010)', () => {
    vi.stubEnv('NEXT_PUBLIC_MEMBERS_LIVE', '1');
    try {
      for (const roles of [['it_admin'], ['sales_rep'], []]) {
        const as: SessionState = fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, roles } } : fixtureSession;
        expect(render(<HomeView />, as)).toMatch(/href="\/settings\/users\/?"/);
      }
    } finally {
      vi.unstubAllEnvs();
    }
  });
  it('links to the owner approval only when the local demo host is set (WEB-062)', () => {
    expect(render(<HomeView />)).not.toMatch(/href="\/approval\/?"/);
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://127.0.0.1:8766');
    vi.stubEnv('NEXT_PUBLIC_DEMO_TOKEN', 't'.repeat(32));
    try {
      expect(render(<HomeView />)).toMatch(/href="\/approval\/?"/);
    } finally {
      vi.unstubAllEnvs();
    }
  });
  it('links to projects only for roles that may see a view, and titles the page (WEB-032)', () => {
    const out = render(<HomeView />);
    expect(out).toMatch(/href="\/projects\/?"/);
    expect(out).toContain(`data-label="${ar.nav.projects}"`);
    const none: SessionState =
      fixtureSession.status === 'ready' ? { ...fixtureSession, claims: { ...fixtureSession.claims, roles: ['accountant'] } } : fixtureSession;
    expect(render(<HomeView />, none)).not.toMatch(/href="\/projects/);
    expect(readFileSync(join(__dirname, '../RouteTitle.tsx'), 'utf8')).toMatch(/const ROUTES = \[[^\]]*'projects'/);
    for (const l of ['ar', 'en'] as const) expect(messages[l].pwa.pageTitle.projects).toBeTruthy();
  });
  it('renders signed-out, error and loading states without the navigation', () => {
    expect(render(null, { status: 'signedOut' })).toContain(ar.state.signedOut.title);
    expect(render(null, { status: 'error' })).toContain(ar.state.error.retry);
    const loading = render(null, { status: 'loading' });
    expect(loading).toContain(ar.state.loading);
    expect(loading).not.toContain('<nav');
  });
  it('keeps the language storage key in one place (firstPaint)', () => {
    const src = readFileSync(join(__dirname, '../Providers.tsx'), 'utf8');
    expect(src).not.toContain("'platform.locale.v1'");
    expect(src).toContain('LOCALE_STORAGE_KEY');
  });
  it('never names the engine in visible text', () => {
    const word = new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i');
    for (const l of ['en', 'ar'] as const) expect(JSON.stringify(messages[l].shell)).not.toMatch(word);
  });
});

describe('shell chrome (WEB-029)', () => {
  const read = (rel: string) => readFileSync(join(__dirname, rel), 'utf8');
  it('builds the lockup from the logo file with token colours and no hex', () => {
    const out = lockupMarkup(read('../../../../../docs/brand/logo/lockup-primary.svg'));
    expect(out).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(out.match(/data-part="mark"/g)).toHaveLength(1);
    expect(out.match(/data-part="word"/g)).toHaveLength(1);
    expect(out).toContain('aria-hidden="true"');
  });
  it('keeps Ask Seshna one tap away with the Latin name isolated', () => {
    const out = render(<HomeView />);
    expect(out).toContain(`aria-label="${ar.dock.label}"`);
    expect(out).toMatch(/class="[^"]*dockLink[^"]*" href="\/chat\/?"/);
    expect(out).toContain('<bdi>Seshna</bdi>');
  });
  it('switches company through a labelled button and listbox, with suspended workspaces disabled', () => {
    const out = render(<HomeView />);
    expect(out).toMatch(/<button[^>]*aria-haspopup="listbox"[^>]*aria-expanded="false"/);
    expect(out).toMatch(/<ul[^>]*role="listbox"[^>]*hidden=""/);
    expect(out.match(/role="option"/g)).toHaveLength(3);
    expect(out).toMatch(/role="option" aria-selected="true"[^>]*>(?:(?!<\/li>).)*Sample Trading Co/);
    expect(out).toMatch(/aria-disabled="true"[^>]*>(?:(?!<\/li>).)*\(موقوفة\)/);
    expect(out).not.toContain('<select');
  });
  it('moves Home and End only to usable options (never to an index with no option)', () => {
    expect(edgeIndex([false, true, true, false], 1, 3)).toBe(1);
    expect(edgeIndex([false, true, true, false], -1, 0)).toBe(2);
    expect(edgeIndex([false, false], 1, 1)).toBe(1);
    expect(edgeIndex([false, false], -1, 0)).toBe(0);
  });
  it('has a visible language switch with Arabic pressed by default', () => {
    const out = render(<HomeView />);
    expect(out).toContain(`role="group" aria-label="${ar.language.label}"`);
    expect(out).toMatch(/lang="ar" dir="rtl"[^>]*aria-pressed="true"[^>]*>عربي</);
    expect(out).toMatch(/lang="en" dir="ltr"[^>]*aria-pressed="false"[^>]*>English</);
    // Phones: one stable button naming the other language, and a non-interactive current-language label.
    expect(out).toMatch(/<span lang="ar" dir="rtl" class="[^"]*">عربي<\/span><button type="button" lang="en" dir="ltr" class="[^"]*">English<\/button>/);
  });
  it('shows the account as a round avatar with an accessible name', () => {
    const out = render(<HomeView />);
    expect(out).toMatch(/aria-label="[^"]*Sample Person[^"]*"[^>]*><span aria-hidden="true">SP<\/span>/);
  });
  it('gives every navigation item an icon and shows the plan status at the bottom', () => {
    const out = render(<HomeView />);
    const nav = out.slice(out.indexOf('<nav aria-label="' + ar.nav.label));
    const links = nav.slice(0, nav.indexOf('</nav>')).match(/<a [^>]*>/g) ?? [];
    expect(links.length).toBeGreaterThan(3);
    expect(nav.match(/<a [^>]*><svg[^>]*aria-hidden="true"/g)).toHaveLength(links.length);
    expect(nav).toContain(messages.ar.marks.progress.title);
    expect(nav).toContain(messages.ar.marks.progress.stage.live);
  });
  it('uses glass only through the foundation variables, with a solid drawer', () => {
    const sheet = read('Shell.module.css');
    expect(sheet.match(/(?:-webkit-)?backdrop-filter: var\(--glass-filter\)/g)).toHaveLength(6); // top bar, side navigation, dock; each with the -webkit- copy
    expect(sheet).not.toMatch(/backdrop-filter: (?!var)/);
    expect(sheet).toMatch(/\.navWrap\[data-open='true'\] \{[^}]*background: var\(--color-surface\)/);
  });
  it('gives phones the top bar room: language moves to the account menu, the company name gets the width (WEB-029)', () => {
    const sheet = read('Shell.module.css');
    const phone = sheet.slice(sheet.indexOf('@media (max-width: 47.9375rem)'));
    expect(phone.slice(0, phone.indexOf('\n}\n'))).toMatch(/\.brand,\s*\.lang \{\s*display: none/);
    expect(read('UserMenu.tsx')).toContain("t('language')");
  });
  it('collapses the side navigation to an icon rail on tablets, with a toggle and tooltips hidden from assistive technology', () => {
    const out = render(<HomeView />);
    expect(out).toMatch(/<button[^>]*aria-expanded="false" aria-controls="app-nav"[^>]*>(?:(?!<\/button>).)*توسيع التنقل/);
    expect(out).toContain('data-rail="collapsed"');
    const sheet = read('Shell.module.css');
    const rail = sheet.slice(sheet.indexOf('@media (min-width: 48rem) and (max-width: 63.9375rem)'));
    expect(rail).toContain("content: attr(data-label) / '';");
    expect(rail).toMatch(/\.navLink:hover::after \{[^}]*visibility: visible/);
    expect(rail).toMatch(/\.navWrap\[data-rail='expanded'\] \.navInner,[^{]*\{[^}]*background: var\(--color-surface\)/);
  });
  it('draws every icon from one family: stroke 1.5, nav icons 20 and button icons 16', () => {
    const out = render(<HomeView />);
    const icons = out.match(/<svg[^>]*class="lucide[^"]*"[^>]*>/g) ?? [];
    expect(icons.length).toBeGreaterThan(4);
    for (const i of icons) expect(i).toContain('stroke-width="1.5"');
    for (const f of ['AppShell.tsx', 'SideNav.tsx', 'WorkspaceSwitcher.tsx', '../home/HomeScreen.tsx', '../chat/Composer.tsx', '../chat/Messages.tsx']) {
      expect(read(f)).not.toContain("from 'lucide-react'");
    }
  });
  it('keeps the phone dock off content: exact bottom padding, hidden with the keyboard or the inline Ask in view', () => {
    const sheet = read('Shell.module.css');
    expect(sheet).toMatch(/\.dock\[data-hidden='true'\] \{[^}]*visibility: hidden/);
    expect(sheet).toContain('padding-block-end: calc(var(--dock-height) + var(--space-3))');
    expect(readFileSync(join(process.cwd(), 'app/src/styles/foundation.css'), 'utf8')).toContain('--dock-height: calc(var(--space-1) + var(--control-lg) + max(var(--space-1), var(--safe-block-end)) + var(--border-width));');
    expect(render(<HomeView />)).not.toMatch(/<nav[^>]*dock[^>]*data-hidden/);
  });
  it('gives the phone dock the look of a secondary button, so a page keeps one main button (WEB-062)', () => {
    const rule = /\.dockLink \{([^}]*)\}/.exec(read('Shell.module.css'))![1]!;
    for (const look of ['box-sizing: border-box', 'border: var(--border-width) solid var(--color-border-control)', 'background: var(--color-surface)', 'color: var(--color-text)']) expect(rule).toContain(look);
    expect(rule).not.toContain('--color-primary');
  });
  it('tints the side navigation glass with the page band (flat, no gradient)', () => {
    const sheet = read('Shell.module.css');
    expect(sheet).toMatch(/\.navWrap \{[^}]*background: var\(--glass-fill-tinted\)/);
    expect(sheet).not.toMatch(/gradient\(/);
  });
  it('writes the prefixed backdrop filter first, so the minifier keeps the unprefixed one Chrome reads (glass blur)', () => {
    for (const f of ['Shell.module.css', '../home/Home.module.css', '../chat/Chat.module.css']) {
      const sheet = read(f);
      expect(sheet).toContain('backdrop-filter: var(--glass-filter)');
      expect(sheet).not.toMatch(/(?<!-webkit-)backdrop-filter: var\(--glass-filter\);\s*-webkit-backdrop-filter/);
    }
  });
});
