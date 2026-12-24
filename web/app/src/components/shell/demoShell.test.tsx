// @vitest-environment jsdom
// WEB-062: the online judge demo's menu in three groups, the line that says whose data a page shows, the console's gate,
// and the pages that read differently online. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { DEMO_PAGES, demoPageOf } from '../../lib/demoPages';
import { fixtureSession } from '../../lib/session';
import { fixtureHomePort } from '../../home/port';
import { reportMessages } from '../../reports/messages';
import ReportsPage from '../../app/(app)/reports/page';
import ConsoleLayout from '../../app/(staff)/console/layout';
import { Providers } from '../Providers';
import { GroupNotice } from './GroupNotice';
import { HomeView } from './HomeView';
import { SessionProvider } from './SessionProvider';
import { SideNav } from './SideNav';

const path = vi.hoisted(() => ({ now: '/home/' }));
vi.mock('next/navigation', () => ({ usePathname: () => path.now }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const claims = { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 };
const session = { status: 'ready' as const, displayName: '', claims, memberships: [{ tenantId: 'demo', name: '', status: 'active' as const }] };
const replace = vi.fn();
let root: Root | null = null;
let host: HTMLElement;
let fetched: ReturnType<typeof vi.fn>;

async function mount(node: ReactNode, locale: Locale = 'en') {
  act(() => root?.unmount());
  document.body.innerHTML = '';
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{node}</NextIntlClientProvider>));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  return host;
}
const links = () => [...host.querySelectorAll('nav a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/'));
const axeClean = async () =>
  (await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } })).violations.map((v) => v.id);

beforeEach(() => {
  vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal('scrollTo', () => undefined);
  fetched = vi.fn(async () => new Response('{"signedIn":true}', { status: 200 }));
  vi.stubGlobal('fetch', fetched);
  replace.mockReset();
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = '';
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('menu', () => {
  it('holds the whole product in three groups, from the page list', async () => {
    for (const locale of ['en', 'ar'] as const) {
      await mount(<SessionProvider initial={session}><SideNav claims={claims} onNavigate={() => undefined} /></SessionProvider>, locale);
      const g = messages[locale].shell.group.heading;
      expect([...host.querySelectorAll('nav h2')].map((h) => h.textContent)).toEqual([g.plan, g.practice, g.more]);
      const [plan, practice, more] = [...host.querySelectorAll('nav section')].map((s) => [...s.querySelectorAll('a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/')));
      expect(plan).toEqual(['/chat/', '/blueprint/', '/approval/']);
      for (const h of practice!) expect(demoPageOf(h)?.path, h).toBe('records');
      for (const p of DEMO_PAGES.filter((x) => x.ready && x.group === 'more')) expect(more!.some((h) => demoPageOf(h) === p), p.path).toBe(true);
      for (const h of links()) expect(demoPageOf(h)?.ready, h).toBe(true);
      expect(await axeClean()).toEqual([]);
    }
  });
  it('is unchanged without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    const c = fixtureSession.status === 'ready' ? fixtureSession.claims : claims;
    await mount(<SessionProvider><SideNav claims={c} onNavigate={() => undefined} /></SessionProvider>);
    expect([...host.querySelectorAll('nav h2')].map((h) => h.textContent)).toEqual(['Workspace', 'Records']);
    expect(links()).toEqual([
      '/home/', '/chat/', '/departments/sales/', '/reports/', '/crm/', '/inbox/', '/marketing/', '/projects/', '/manufacturing/', '/payroll/', '/blueprint/', '/settings/branding/', '/settings/documents/',
      '/records/customer/', '/records/item/', '/records/sales_order/', '/records/sales_invoice/',
    ]);
  });
});

describe('the line that says whose data this is', () => {
  it.each(['en', 'ar'] as const)('names the group of the page (%s)', async (locale) => {
    const n = messages[locale].shell.group.notice;
    for (const [url, words] of [['/records/', n.practice], ['/records/item/', n.practice], ['/settings/documents/', n.more], ['/practice/', n.practice], ['/console/audit/', n.console]] as const) {
      path.now = url;
      await mount(<GroupNotice />, locale);
      expect(host.textContent, url).toContain(words);
      expect(await axeClean()).toEqual([]);
    }
    expect(host.querySelector('a')!.getAttribute('href')).toMatch(/^\/chat\/?$/);
    for (const url of ['/chat/', '/blueprint/', '/approval/', '/demo/', '/login/']) {
      path.now = url;
      await mount(<GroupNotice />, locale);
      expect(host.textContent, url).toBe('');
    }
  });
});

describe('staff console', () => {
  const layout = <Providers initialLocale="en"><ConsoleLayout><p>inside</p></ConsoleLayout></Providers>;
  it('sends a visitor without a session to the sign-in page, and shows nothing of it', async () => {
    vi.stubGlobal('location', { ...window.location, replace });
    fetched.mockResolvedValue(new Response('{"signedIn":false}', { status: 200 }));
    await mount(layout);
    expect(replace).toHaveBeenCalledWith('/demo/');
    expect(host.textContent).not.toContain('inside');
  });
  it('shows nothing of it when the service cannot say', async () => {
    fetched.mockResolvedValue(new Response('', { status: 500 }));
    await mount(layout);
    expect(host.textContent).toContain(messages.en.demo.error);
    expect(host.textContent).not.toContain('inside');
  });
  it('has the demo notice and its own line for a judge', async () => {
    path.now = '/console/';
    await mount(layout);
    expect(host.textContent).toContain(messages.en.demo.notice);
    expect(host.textContent).toContain(messages.en.shell.group.notice.console);
    expect(host.textContent).toContain('inside');
  });
  it('asks nothing without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(layout);
    expect(host.textContent).toContain('inside');
    expect(host.textContent).not.toContain(messages.en.demo.notice);
    expect(fetched).not.toHaveBeenCalled();
  });
});

describe('pages that read differently online', () => {
  it('reports show the sample figures and ask no server', async () => {
    await mount(<SessionProvider initial={session}><ReportsPage /></SessionProvider>);
    expect(host.textContent).toContain(reportMessages.en.sampleNotice);
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(fetched).not.toHaveBeenCalled();
  });
  it('home shows the sample overview, with nothing that reads as live or as theirs', async () => {
    for (const locale of ['en', 'ar'] as const) {
      await mount(<SessionProvider initial={session}><HomeView /></SessionProvider>, locale);
      const m = messages[locale];
      expect(host.querySelector('h1')!.textContent).toBe(m.shell.group.welcome);
      expect(host.textContent).toContain(m.home.kpis.title);
      expect(host.textContent).not.toContain(m.home.status.live);
      expect(host.querySelector('form')).toBeNull(); // it could not be answered from records
      expect(host.querySelector('a[href^="/chat"]')).toBeNull();
    }
  });
  it('keeps the sample companies only without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(await fixtureHomePort.overview(claims)).toBeNull();
  });
});
