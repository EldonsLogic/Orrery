// @vitest-environment jsdom
// WEB-011: what a person sees: the guard on an address, the start page by role, and the plan while it is read, late or broken.
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import axe from 'axe-core';
import { samplePlan } from '../../access/sample';
import AppLayout from '../../app/(app)/layout';
import ApprovalBlockedPage from '../../app/(app)/approval/blocked/page';
import ApprovalPage from '../../app/(app)/approval/page';
import BlueprintPage from '../../app/(app)/blueprint/page';
import ChatPage from '../../app/(app)/chat/page';
import CustomersPage from '../../app/(app)/records/[entity]/page';
import OnboardingPage from '../../app/(app)/onboarding/page';
import { messages, type Locale } from '../../i18n';
import { fixtureSession, NEW_COMPANY, type SessionState } from '../../lib/session';
import { LiveUpdates } from '../../updates/LiveUpdates';
import { Providers } from '../Providers';
import { AppShell } from './AppShell';
import { HomeView } from './HomeView';
import { PageGate } from './PageGate';
import { SessionProvider, type PlanPort } from './SessionProvider';

const path = vi.hoisted(() => ({ now: '/home/' }));
vi.mock('./BrandLockup', () => ({ BrandLockup: () => null }));
vi.mock('next/navigation', () => ({ notFound: () => { throw new Error('not found'); }, usePathname: () => path.now, useRouter: () => ({ push() {}, replace() {}, refresh() {} }), useSearchParams: () => new URLSearchParams() }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
const as = (...roles: string[]): SessionState => ({ ...ready, claims: { ...ready.claims, roles } });
let root: Root | null = null;
beforeEach(() => void vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
afterEach(() => { act(() => root?.unmount()); vi.unstubAllGlobals(); root = null; document.body.innerHTML = ''; localStorage.clear(); });

async function show(node: ReactNode, locale: Locale = 'en') {
  localStorage.setItem('platform.locale.v1', locale);
  const host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<Providers initialLocale={locale}>{node}</Providers>));
  return host;
}
const at = (address: string, session: SessionState, planPort?: PlanPort, locale?: Locale, page: ReactNode = <p>SECRET</p>) => {
  path.now = address;
  return show(<SessionProvider initial={session} planPort={planPort}><AppShell><PageGate>{page}</PageGate></AppShell></SessionProvider>, locale);
};
const links = (host: Element) => [...host.querySelectorAll('nav[aria-label] section a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/'));

describe('a closed address', () => {
  it.each(['en', 'ar'] as const)('says so, names who can give access and leads home, in %s', async (l) => {
    const host = await at('/payroll/', as('sales_rep'), undefined, l);
    const t = messages[l].shell.access;
    expect(host.textContent).not.toContain('SECRET');
    expect(host.querySelector('main h1')?.textContent).toBe(t.title);
    expect(host.querySelector('main')?.textContent).toContain(l === 'en' ? 'this role: \u2068Owner\u2069' : 'هذا الدور: \u2068المالك\u2069');
    expect(host.querySelector('main a')?.getAttribute('href')).toMatch(/^\/home\/?$/);
    expect(host.querySelector('[data-page-state="error"]')).not.toBeNull();
  });
  it('gives the same answer for a module that is off, a role outside its list and an address nobody knows', async () => {
    const modules = Object.fromEntries(Object.entries(samplePlan.modules).filter(([k]) => k !== 'crm'));
    const answers = [];
    for (const [address, role, port] of [['/crm/', 'owner', { now: () => ({ ...samplePlan, modules }) }], ['/crm/', 'accountant', undefined], ['/nothing/', 'owner', undefined]] as const) {
      answers.push((await at(address, as(role), port)).querySelector('main')!.innerHTML);
      act(() => root!.unmount());
    }
    expect(new Set(answers).size).toBe(1);
  });
  it('tells a role for one place that nobody can open it today', async () => {
    const text = (await at('/records/item/', as('warehouse_keeper'))).querySelector('main')!.textContent!;
    expect(text).toContain(messages.en.shell.access.place);
    expect(text).not.toContain('Owner');
  });
  it('is guarded by the layout itself', async () => {
    path.now = '/homes/';
    expect((await show(<AppLayout><p>SECRET</p></AppLayout>)).textContent).not.toContain('SECRET');
    act(() => root!.unmount());
    path.now = '/reports/'; // the sample session is the owner's
    expect((await show(<AppLayout><p>SECRET</p></AppLayout>)).textContent).toContain('SECRET');
  });
});

describe('a company without an applied plan', () => {
  const answer = (firstOwner: boolean): PlanPort => ({ now: () => ({ applied: false, firstOwner }) });
  const EARLY = ['/home/', '/onboarding/', '/chat/', '/blueprint/'];
  it.each(['en', 'ar'] as const)('opens the interview, the plan and its approval for the first owner, whatever the token says, in %s', async (l) => {
    const t = messages[l].shell.access.noPlan;
    for (const roles of [[], ['owner'], ['anything']]) {
      const host = await at('/home/', as(...roles), answer(true), l, <HomeView />);
      expect(links(host)).toEqual(EARLY);
      expect(host.querySelector('main')!.textContent).toContain(t.start);
      act(() => root!.unmount());
    }
    expect((await at('/approval/', as('owner'), answer(true), l)).textContent).toContain('SECRET');
    act(() => root!.unmount());
    const closed = await at('/crm/', as('owner'), answer(true), l);
    expect(closed.textContent).not.toContain('SECRET');
    expect(closed.querySelector('main')!.textContent).toContain(t.later);
  });
  it.each(['/chat/', '/onboarding/', '/blueprint/', '/approval/', '/crm/'])('keeps %s closed for everybody else, also with the role owner', async (address) => {
    const host = await at(address, as('owner'), answer(false));
    expect(host.textContent).not.toContain('SECRET');
    expect(links(host)).toEqual(['/home/']);
    expect(host.querySelector('main')!.textContent).toContain(messages.en.shell.access.noPlan.wait);
  });
  it('tells everybody else on the start page what they wait for', async () => {
    const host = await at('/home/', as('sales_rep'), answer(false), 'en', <HomeView />);
    expect(host.querySelector('main')!.textContent).toContain(messages.en.shell.access.noPlan.wait);
    expect(host.querySelector('a[href^="/chat"]')).toBeNull();
  });
  // The real pages, not a stand-in: a page that the guard opens can still refuse by itself.
  const PAGES = [['/onboarding/', OnboardingPage], ['/chat/', ChatPage], ['/blueprint/', BlueprintPage], ['/approval/', ApprovalPage], ['/approval/blocked/', ApprovalBlockedPage]] as const;
  const newOwner = (name: string): SessionState => ({ ...ready, claims: { ...ready.claims, tenantId: NEW_COMPANY, roles: [] }, memberships: [{ tenantId: NEW_COMPANY, name, status: 'active' }] });
  const OTHERS = /Sample Trading|Example Trading|Example Foods|العينة|المثال/;
  it.each((['en', 'ar'] as const).flatMap((l) => PAGES.map(([address, Page]) => [address, l, Page] as const)))('draws %s for the first owner in %s, and names no other company', async (address, l, Page) => {
    const main = (await at(address, newOwner('Palm Test Co'), undefined, l, <Page />)).querySelector('main')!;
    expect(main.querySelector('[data-page-state="error"]')).toBeNull();
    expect(main.querySelectorAll('h1')).toHaveLength(1);
    expect(main.textContent).not.toMatch(OTHERS);
    if (/blueprint|approval/.test(address)) expect(main.textContent).toContain('Palm Test Co');
    if (address === '/blueprint/') expect(main.querySelector('#bp-decision')).not.toBeNull(); // the whole plan, and the decision on it
  });
  it.each(PAGES)('draws nothing of %s for anybody else in that company', async (address, Page) => {
    const host = await at(address, as('owner'), answer(false), 'en', <Page />);
    expect(host.querySelector('main h1')!.textContent).toBe(messages.en.shell.access.title);
  });
  it('is one of the sample companies, and shows no sample notices', async () => {
    const mine = as('owner') as typeof ready;
    const host = await at('/home/', { ...mine, claims: { ...mine.claims, tenantId: NEW_COMPANY } }, undefined, 'en', <><HomeView /><LiveUpdates /></>);
    expect(links(host)).toEqual(EARLY);
    expect(host.textContent).not.toContain(messages.en.notifications.titles.agents.run_drafts);
    expect(host.querySelector('header a[href*="#"]')).toBeNull();
  });
});

describe('the way to an export', () => {
  it.each([['owner', true], ['sales_rep', false]] as const)('is on the list of customers for %s: %s', async (role, there) => {
    const page = await CustomersPage({ params: Promise.resolve({ entity: 'customer' }) });
    const host = await at('/records/customer/', as(role), undefined, 'en', page);
    expect(host.querySelector('main table, main ul')).not.toBeNull();
    expect(host.querySelector('main a[href*="/export"]') !== null).toBe(there);
  });
});

describe('the start page', () => {
  it('lists what the roles open, the same as the menu', async () => {
    const host = await at('/home/', as('sales_rep'), undefined, 'en', <HomeView />);
    const tiles = [...host.querySelectorAll('main ul a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/'));
    expect(tiles).toEqual(links(host).filter((h) => h !== '/home/'));
    expect(tiles).toContain('/crm/');
    expect(host.querySelector('ul[aria-labelledby="kpi-title"]')).toBeNull();
  });
  it('is the overview for the owner, and asks for no figures for anybody without it', async () => {
    const overview = vi.fn(async () => null);
    await at('/home/', as('sales_rep'), undefined, 'en', <HomeView port={{ overview }} />);
    expect(overview).not.toHaveBeenCalled();
    act(() => root!.unmount());
    await at('/home/', as('owner', 'left_over'), undefined, 'en', <HomeView port={{ overview }} />);
    expect(overview).not.toHaveBeenCalled(); // a role that the plan does not have closes the figures here as well
    act(() => root!.unmount());
    await at('/home/', as('owner'), undefined, 'en', <HomeView port={{ overview }} />);
    expect(overview).toHaveBeenCalledTimes(1);
  });
  it('says that there is nothing and who can give access, for a role the plan does not have', async () => {
    const host = await at('/home/', as('nobody'), undefined, 'en', <HomeView />);
    expect(links(host)).toEqual(['/home/']);
    expect(host.querySelector('main')?.textContent).toContain('Owner');
    expect(host.textContent).toContain(messages.en.shell.nav.empty);
    expect(host.querySelector('a[href^="/chat"]')).toBeNull(); // the phone's way to the chat goes with it
  });
});

describe('the sample notices', () => {
  const HR = messages.en.notifications.titles.hr.item_updated, INBOX = messages.en.notifications.titles.inbox.approval_needed;
  it.each([['owner', true], ['sales_rep', false], ['warehouse_keeper', false]] as const)('shows %s those of the inbox: %s', async (role, sees) => {
    const text = (await at('/home/', as(role), undefined, 'en', <LiveUpdates />)).querySelector('main')!.textContent!;
    expect(text).toContain(messages.en.notifications.titles.agents.run_drafts);
    for (const title of [INBOX, HR]) expect(text.includes(title)).toBe(sees);
  });
  it('shows none, and no count, without a role that the plan has or without a plan', async () => {
    for (const [role, port] of [['nobody', undefined], ['owner', { now: () => null }]] as const) {
      const host = await at('/home/', as(role), port, 'en', <LiveUpdates />);
      expect(host.querySelector('main')!.textContent).toBe('');
      expect(host.querySelector('header a[href*="#"]')).toBeNull();
      act(() => root!.unmount());
    }
  });
});

describe('the plan from a server', () => {
  const later = () => {
    const asked: Array<{ give: (v: unknown) => void; fail: () => void; signal: AbortSignal }> = [];
    const port: PlanPort = { read: (_c, signal) => new Promise((give, no) => asked.push({ give, fail: () => no(new Error('x')), signal })) };
    return { asked, port };
  };
  it('opens nothing while it is read, then what it says', async () => {
    const { asked, port } = later();
    const host = await at('/reports/', as('owner'), port);
    expect(host.querySelector('[data-page-state="loading"]')).not.toBeNull();
    expect(links(host)).toEqual(['/home/']);
    await act(async () => asked[0]!.give(samplePlan));
    expect(host.textContent).toContain('SECRET');
  });
  it.each(['fails', 'cannot be read'])('opens only the start page when it %s, and asks again on request', async (how) => {
    const { asked, port } = later();
    const host = await at('/reports/', as('owner'), port);
    await act(async () => (how === 'fails' ? asked[0]!.fail() : asked[0]!.give({ ...samplePlan, roles: 'all' })));
    expect(host.textContent).not.toContain('SECRET');
    expect(links(host)).toEqual(['/home/']);
    expect(host.querySelector('main')?.textContent).toContain(messages.en.shell.access.failed.title);
    const again = [...host.querySelectorAll('main button')].find((b) => b.textContent === messages.en.shell.access.failed.retry) as HTMLButtonElement;
    again.focus();
    await act(async () => again.click());
    expect(asked).toHaveLength(2);
    expect(again.isConnected).toBe(false);
    expect(document.activeElement).toBe(host.querySelector('main')); // the button is gone, the keyboard stays in the page
    await act(async () => asked[1]!.give(samplePlan));
    expect(host.textContent).toContain('SECRET');
  });
  it('drops the plan of one company when the person changes to another', async () => {
    const { asked, port } = later();
    const host = await at('/reports/', as('owner'), port);
    await act(async () => asked[0]!.give(samplePlan));
    await act(async () => host.querySelector<HTMLButtonElement>('header button[aria-haspopup]')!.click());
    const other = [...host.querySelectorAll<HTMLElement>('[role="option"], [role="menuitem"], [role="menuitemradio"]')].find((o) => o.textContent?.includes('Example Foods'))!;
    await act(async () => other.click());
    expect(asked).toHaveLength(2);
    expect(host.textContent).not.toContain('SECRET');
    expect(asked[0]!.signal.aborted).toBe(true);
    await act(async () => asked[1]!.fail());
    expect(host.textContent).not.toContain('SECRET');
  });
  it.each([['before the answer for the new company', false], ['after it', true]] as const)('does not use an answer for the old company that comes %s', async (_when, first) => {
    const { asked, port } = later();
    const host = await at('/crm/', as('owner'), port);
    await act(async () => host.querySelector<HTMLButtonElement>('header button[aria-haspopup]')!.click());
    const other = [...host.querySelectorAll<HTMLElement>('[role="option"], [role="menuitem"], [role="menuitemradio"]')].find((o) => o.textContent?.includes('Example Foods'))!;
    await act(async () => other.click());
    expect(asked).toHaveLength(2);
    const withoutSales = { ...samplePlan, modules: Object.fromEntries(Object.entries(samplePlan.modules).filter(([k]) => k !== 'crm')) };
    if (first) await act(async () => asked[1]!.give(samplePlan));
    await act(async () => asked[0]!.give(first ? withoutSales : samplePlan));
    // Before: nothing opens by the old company's plan. After: the plan that is in use stays.
    expect(host.textContent!.includes('SECRET')).toBe(first);
    if (!first) await act(async () => asked[1]!.give(withoutSales));
    expect(host.textContent!.includes('SECRET')).toBe(first);
  });
});

describe('accessibility', () => {
  it.each([['/payroll/', 'sales_rep', 'en'], ['/payroll/', 'sales_rep', 'ar'], ['/home/', 'sales_rep', 'en'], ['/home/', 'warehouse_keeper', 'ar'], ['/home/', 'nobody', 'en'], ['/home/', 'first owner', 'ar']] as const)('axe finds nothing on %s as %s in %s, and the menu marks the page', async (address, role, l) => {
    const port: PlanPort | undefined = role === 'first owner' ? { now: () => ({ applied: false, firstOwner: true }) } : undefined;
    const host = await at(address, as(role), port, l, <HomeView />);
    const { violations } = await axe.run(host, { rules: { 'color-contrast': { enabled: false } } });
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' ')}`)).toEqual([]);
    expect(host.querySelectorAll('nav a[aria-current="page"]')).toHaveLength(address === '/home/' ? 1 : 0);
    expect(host.querySelectorAll('main')).toHaveLength(1);
    expect(host.querySelectorAll('h1')).toHaveLength(1);
    const names = [...host.querySelectorAll('nav')].map((n) => n.getAttribute('aria-label'));
    expect(new Set(names).size).toBe(names.length);
  });
});
