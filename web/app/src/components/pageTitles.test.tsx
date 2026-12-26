// @vitest-environment jsdom
// WEB-062: a page keeps its own title after a full load, and has its main heading before there is anything to show.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { LiveApproval } from '../approval/LiveApproval';
import { LiveBlueprint } from './blueprint/LiveBlueprint';
import { composeTitle, RouteTitle } from './RouteTitle';

const path = vi.hoisted(() => ({ now: '/approval/' }));
vi.mock('next/navigation', () => ({ usePathname: () => path.now }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
beforeEach(() => vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1'));
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  document.head.innerHTML = '';
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
async function mount(ui: React.ReactNode, locale: 'ar' | 'en') {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(<NextIntlClientProvider locale={locale} messages={messages[locale]}>{ui}</NextIntlClientProvider>));
  return host;
}
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));

describe('page title', () => {
  it('names no page of the demo in any other build, where these addresses are not found', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    for (const [url, title] of [...['/practice/', '/approvals/', '/reminders/', '/ask/', '/accountant/', '/tools/', '/search/', '/notifications/', '/documents/', '/files/', '/connections/', '/memory/'].map((u) => [u, null] as const), ['/console/controls/', messages.en.pwa.pageTitle.console], ['/settings/users/', messages.en.settingsUsers.title], ['/home/', messages.en.pwa.pageTitle.home]] as const) {
      path.now = url;
      await mount(<RouteTitle />, 'en');
      expect(document.title, url).toBe(composeTitle(title, messages.en.pwa.name));
      act(() => root!.unmount());
      root = null;
    }
  });
  it.each([['/approval/', 'approval'], ['/blueprint/', 'blueprint']] as const)('stays on %s when the document puts the default one back', async (url, route) => {
    for (const locale of ['en', 'ar'] as const) {
      path.now = url;
      document.head.innerHTML = '<title>Seshna</title>';
      await mount(<RouteTitle />, locale);
      const wanted = composeTitle((messages[locale].pwa.pageTitle as Record<string, string>)[route]!, messages[locale].pwa.name);
      expect(document.title).toBe(wanted);
      document.querySelector('title')!.textContent = 'Seshna'; // what loading does: the built page's own title again
      await settle();
      expect(document.title).toBe(wanted);
      document.head.innerHTML = '<title>Seshna</title>'; // or a new element in its place
      await settle();
      expect(document.title).toBe(wanted);
      act(() => root!.unmount());
      root = null;
    }
  });
  it.each([['/ask/', 'practiceAsk'], ['/reminders/', 'practiceReminders'], ['/approvals/', 'approvals'], ['/practice/', 'practice'], ['/settings/users/', 'settingsUsers'], ['/notifications/', 'demoNotifications'], ['/documents/', 'demoDocuments'], ['/files/', 'demoFiles'], ['/connections/', 'demoConnections'], ['/memory/', 'demoMemory'], ['/console/controls/', 'demoControls']] as const)('names %s by its own words', async (url, block) => {
    for (const locale of ['en', 'ar'] as const) {
      path.now = url;
      await mount(<RouteTitle />, locale);
      expect(document.title).toBe(composeTitle(messages[locale][block].title, messages[locale].pwa.name));
      act(() => root!.unmount());
      root = null;
    }
  });
  it.each([['/accountant/', 'accountant'], ['/tools/', 'tools'], ['/search/', 'search'], ['/reports/', 'reports'], ['/departments/sales/', 'departments'], ['/settings/branding/', 'branding'], ['/settings/documents/', 'documents']] as const)('names %s', async (url, route) => {
    for (const locale of ['en', 'ar'] as const) {
      path.now = url;
      await mount(<RouteTitle />, locale);
      const wanted = (messages[locale].pwa.pageTitle as Record<string, string>)[route]!;
      expect(wanted).toBeTruthy();
      expect(document.title).toBe(composeTitle(wanted, messages[locale].pwa.name));
      act(() => root!.unmount());
      root = null;
    }
  });
  it('names the practice company', async () => {
    for (const locale of ['en', 'ar'] as const) {
      path.now = '/practice/';
      await mount(<RouteTitle />, locale);
      expect(document.title).toBe(composeTitle(messages[locale].practice.title, messages[locale].pwa.name));
      act(() => root!.unmount());
      root = null;
    }
  });
  it('follows the address while it stays mounted, and knows the staff controls only below the console', async () => {
    const name = messages.en.pwa.name;
    path.now = '/home/';
    await mount(<RouteTitle />, 'en');
    for (const [url, title] of [['/crm/', messages.en.pwa.pageTitle.crm], ['/console/controls/', messages.en.demoControls.title], ['/records/controls/', messages.en.pwa.pageTitle.records], ['/home/', messages.en.pwa.pageTitle.home]] as const) {
      path.now = url;
      await act(async () => root!.render(<NextIntlClientProvider locale="en" messages={messages.en}><RouteTitle /></NextIntlClientProvider>));
      expect(document.title, url).toBe(composeTitle(title, name));
      document.querySelector('title')!.textContent = 'Seshna'; // the watch of the page before is gone, this one's holds
      await settle();
      expect(document.title, url).toBe(composeTitle(title, name));
    }
  });
  it('leaves a title alone on a page it has no name for', async () => {
    path.now = '/preview/';
    document.head.innerHTML = '<title>Seshna</title>';
    await mount(<RouteTitle />, 'en');
    document.title = 'Its own';
    await settle();
    expect(document.title).toBe('Its own');
  });
});

describe('main heading before the interview is done', () => {
  const services = { url: 'http://127.0.0.1:8787', token: 't'.repeat(32) };
  const answer = (status: number, body: unknown) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })));
  it.each([
    ['incomplete', 200, { status: 'incomplete' }],
    ['error', 500, {}],
  ] as const)('is on the plan and approval pages, once (%s)', async (_state, status, body) => {
    for (const locale of ['en', 'ar'] as const) {
      for (const [ui, title] of [
        [<LiveBlueprint key="b" services={services} roles={['owner']} locale={locale} />, messages[locale].blueprint.title],
        [<LiveApproval key="a" services={services} />, messages[locale].ownerApproval.title],
      ] as const) {
        answer(status, body);
        const el = await mount(ui, locale);
        await settle();
        expect([...el.querySelectorAll('h1')].map((h) => h.textContent)).toEqual([title]);
        expect(el.textContent!.split(title)).toHaveLength(2);
        act(() => root!.unmount());
        root = null;
        el.remove();
      }
    }
  });
});
