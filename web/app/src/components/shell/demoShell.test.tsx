// @vitest-environment jsdom
// WEB-062: the online judge demo's menu in four groups, the line that says whose data a page shows, the console's gate,
// and the pages that read differently online. The service is a fake; no request leaves the test.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import axe from 'axe-core';
import { messages, type Locale } from '../../i18n';
import { DEMO_GROUPS, DEMO_PAGES, demoPageOf } from '../../lib/demoPages';
import { fixtureSession } from '../../lib/session';
import { fixtureHomePort } from '../../home/port';
import AppLayout from '../../app/(app)/layout';
import ConsoleLayout from '../../app/(staff)/console/layout';
import { DemoArea } from '../../demo/DemoArea';
import { BUSY_GAPS, patientFetch } from '../../demo/patient';
import { fixtureRequests } from '../../factory/fixture';
import { actionState } from '../../factory/model';
import { fixturePort } from '../../factory/port';
import { ReviewActions } from '../factory/ReviewActions';
import { Builder } from '../email-builder/Builder';
import { templates } from '../email-builder/fixture';
import { conversations } from '../inbox/fixture';
import { ConversationList } from '../inbox/InboxViews';
import { OutcomeAlert } from '../packpublish/PackDetail';
import { accessFor } from '../payroll/access';
import { ExportIndex } from '../payroll/ExportViews';
import { RecordPageScreen } from '../records/DemoScreens';
import { BrandingScreen } from '../settings/branding/BrandingScreen';
import { DocumentTemplatesScreen } from '../settings/documents/DocumentTemplatesScreen';
import { Providers } from '../Providers';
import AskPage from '../../app/(app)/ask/page';
import RemindersPage from '../../app/(app)/reminders/page';
import { AppShell } from './AppShell';
import { GroupNotice } from './GroupNotice';
import { SessionProvider, useSession } from './SessionProvider';
import { readPlan } from '../../access/plan';
import { samplePlan } from '../../access/sample';
import { SideNav } from './SideNav';

const path = vi.hoisted(() => ({ now: '/home/' }));
vi.mock('./BrandLockup', () => ({ BrandLockup: () => null })); // the build reads the logo file from its own folder
vi.mock('next/navigation', () => ({ usePathname: () => path.now, useSearchParams: () => new URLSearchParams(), notFound: () => { throw new Error('not found'); } }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const plan = { status: 'ready' as const, plan: readPlan(samplePlan)! };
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
  localStorage.clear();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('menu', () => {
  const heads = (locale: Locale) => DEMO_GROUPS.map((g) => messages[locale].shell.group.heading[g]);
  /** The path of each menu entry in the page list, by group, as the visitor reads them from top to bottom. */
  const menu = () => [...host.querySelectorAll('#app-nav nav section')].map((s) => [...s.querySelectorAll('a')].map((a) => demoPageOf(a.getAttribute('href')!)?.path));
  const wanted = () => DEMO_GROUPS.map((g) => DEMO_PAGES.filter((p) => p.ready && p.group === g).map((p) => p.path));
  const page = (at: string) => (at.startsWith('/console') ? <ConsoleLayout><h1>page</h1></ConsoleLayout> : <DemoArea brand={null}><h1>page</h1></DemoArea>);

  it.each(['en', 'ar'] as const)('is the page list: every ready page once, in its group and order (%s)', async (locale) => {
    localStorage.setItem('platform.locale.v1', locale);
    for (const at of ['/chat/', '/home/', '/payroll/exports/', '/console/']) {
      path.now = at;
      await mount(<Providers initialLocale={locale}>{page(at)}</Providers>, locale);
      expect(menu(), at).toEqual(wanted());
      expect([...host.querySelectorAll('#app-nav nav h2')].map((h) => h.textContent), at).toEqual(heads(locale));
      for (const a of host.querySelectorAll('#app-nav nav a')) expect(a.textContent, a.getAttribute('href')!).not.toMatch(/^$|\w\.\w/); // its own words, no key
      expect(host.querySelectorAll('main')).toHaveLength(1);
      expect(await axeClean(), at).toEqual([]);
    }
  });
  it('needs no role to list a page, so no page of the list can be missing', async () => {
    await mount(<SessionProvider initial={session}><div id="app-nav"><SideNav claims={{ ...claims, roles: [] }} onNavigate={() => undefined} /></div></SessionProvider>);
    expect(menu()).toEqual(wanted());
  });
  it('marks one page as the open one, the closest', async () => {
    for (const [at, open] of [['/marketing/', 'marketing'], ['/marketing/email/launch/', 'marketing/email'], ['/payroll/runs/x/', 'payroll'], ['/payroll/exports/qatar-wps/', 'payroll/exports'],
      ['/departments/purchasing/', 'departments'], ['/console/', 'console'], ['/console/packs/', 'console/packs'], ['/records/item/', 'records'], ['/approvals/', 'approvals']] as const) {
      path.now = at;
      await mount(<SessionProvider initial={session}><SideNav claims={claims} onNavigate={() => undefined} /></SessionProvider>);
      expect([...host.querySelectorAll('[aria-current=page]')].map((a) => demoPageOf(a.getAttribute('href')!)?.path), at).toEqual([open]);
    }
  });
  it('says when more pages are below, and brings them into view', async () => {
    path.now = '/chat/';
    await mount(<Providers initialLocale="en">{page('/chat/')}</Providers>);
    const box = host.querySelector<HTMLElement>('#app-nav nav')!.parentElement!;
    const more = () => [...host.querySelectorAll<HTMLButtonElement>('#app-nav button')].find((b) => b.textContent === messages.en.shell.group.below);
    expect(more()).toBeUndefined(); // everything fits
    const by = vi.fn();
    Object.defineProperties(box, { scrollHeight: { value: 1200 }, clientHeight: { value: 700 }, scrollBy: { value: by } });
    const moved = (top: number) => act(async () => { box.scrollTop = top; box.dispatchEvent(new Event('scroll')); });
    await moved(0);
    expect(box.contains(more()!)).toBe(false); // beside the part that scrolls, so it covers no page of the menu
    act(() => more()!.click());
    expect(by).toHaveBeenCalledWith(expect.objectContaining({ top: expect.any(Number) }));
    expect(by.mock.calls[0]![0].top).toBeGreaterThan(300);
    expect(await axeClean()).toEqual([]);
    await moved(500);
    expect(more()).toBeUndefined(); // the end
    // Worked with the keyboard, the button that goes hands the focus to the last page of the menu; otherwise the focus stays.
    expect(document.activeElement).toBe(document.body);
    await moved(0);
    more()!.focus();
    await moved(500);
    expect(more()).toBeUndefined();
    expect(document.activeElement).toBe([...box.querySelectorAll('a')].at(-1));
  });
  it.each([[500, false], [630, true], [660, true], [900, true]])('brings the open page to the middle when it is below, or where the button may come (%i of 700)', async (top, moves) => {
    path.now = '/inbox/';
    const rect = (y: number, height: number) => ({ top: y, bottom: y + height, height }) as DOMRect;
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return this.getAttribute('aria-current') === 'page' ? rect(100 + top, 36) : rect(100, 700);
    });
    await mount(<SessionProvider initial={session}><div id="app-nav"><SideNav claims={claims} onNavigate={() => undefined} /></div></SessionProvider>);
    expect(host.querySelector('#app-nav')!.scrollTop).toBe(moves ? top - 350 : 0);
    vi.restoreAllMocks();
  });
  it('opens the questions and the reminders only in the demo', () => {
    expect(() => RemindersPage()).not.toThrow();
    expect(() => AskPage()).not.toThrow();
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(() => RemindersPage()).toThrow('not found');
    expect(() => AskPage()).toThrow('not found');
  });
  it('keeps the phone dock away from the page that is itself a place to ask', async () => {
    const dock = () => host.querySelector(`nav[aria-label="${messages.en.practiceAsk.title}"]`)!;
    path.now = '/reminders/';
    await mount(<Providers initialLocale="en"><DemoArea brand={null}><RemindersPage /></DemoArea></Providers>);
    expect(dock().getAttribute('data-hidden')).toBeNull();
    path.now = '/ask/';
    await mount(<Providers initialLocale="en"><DemoArea brand={null}><AskPage /></DemoArea></Providers>);
    expect(dock().getAttribute('data-hidden')).toBe('true');
  });
  it.each(['en', 'ar'] as const)('asks about the figures where the figures are, and opens the interview elsewhere (%s)', async (locale) => {
    localStorage.setItem('platform.locale.v1', locale);
    const m = messages[locale];
    for (const [at, to, words] of [['/home/', '/ask/', m.practiceAsk.title], ['/records/item/', '/ask/', m.practiceAsk.title], ['/blueprint/', '/chat/', m.shell.dock.label], ['/crm/', '/chat/', m.shell.dock.label]] as const) {
      path.now = at;
      await mount(<Providers initialLocale={locale}>{page(at)}</Providers>, locale);
      const dock = host.querySelector(`nav[aria-label="${words}"] a`)!;
      expect([dock?.getAttribute('href')?.replace(/\/?$/, '/'), dock?.textContent], at).toEqual([to, words]);
    }
  });
  it('does not move the menu of the product itself', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    path.now = '/inbox/';
    const rect = (y: number, height: number) => ({ top: y, bottom: y + height, height }) as DOMRect;
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return this.getAttribute('aria-current') === 'page' ? rect(1000, 36) : rect(100, 700);
    });
    await mount(<SessionProvider><div id="app-nav"><SideNav access={plan} claims={claims} onNavigate={() => undefined} /></div></SessionProvider>);
    expect(host.querySelector('[aria-current=page]')).not.toBeNull();
    expect(host.querySelector('#app-nav')!.scrollTop).toBe(0);
    vi.restoreAllMocks();
  });
  it('is unchanged without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    const c = fixtureSession.status === 'ready' ? fixtureSession.claims : claims;
    await mount(<SessionProvider><SideNav access={plan} claims={c} onNavigate={() => undefined} /></SessionProvider>);
    expect([...host.querySelectorAll('nav h2')].map((h) => h.textContent)).toEqual(['Workspace', 'Records']);
    expect(links()).toEqual([
      '/home/', '/chat/', '/departments/sales/', '/reports/', '/crm/', '/inbox/', '/marketing/', '/projects/', '/manufacturing/', '/payroll/', '/blueprint/', '/settings/users/', '/settings/branding/', '/settings/documents/',
      '/records/customer/', '/records/item/', '/records/sales_order/', '/records/sales_invoice/',
    ]);
    for (const at of ['/home/', '/records/', '/reports/', '/departments/sales/']) {
      path.now = at;
      await mount(<Providers initialLocale="en"><SessionProvider initial={session}><AppShell>{null}</AppShell></SessionProvider></Providers>);
      const dock = host.querySelector(`nav[aria-label="${messages.en.shell.dock.label}"] a`);
      expect(dock?.getAttribute('href')?.replace(/\/?$/, '/'), at).toBe('/chat/'); // Ask is a page of the demo only
    }
  });
});

describe('the frame of the pages', () => {
  const heads = () => [...host.querySelectorAll('#app-nav nav h2')].map((h) => h.textContent);
  const inside = <Providers initialLocale="en"><AppLayout><Who /></AppLayout></Providers>;
  function Who() {
    return <pre>{JSON.stringify(useSession().session)}</pre>;
  }
  it('is the demo with the switch: the pages see an owner without a second factor, and nobody else', async () => {
    path.now = '/crm/';
    await mount(inside);
    expect(heads()).toEqual(DEMO_GROUPS.map((g) => messages.en.shell.group.heading[g]));
    expect(host.querySelector('main')!.textContent).toContain(messages.en.shell.group.notice.short.more);
    expect(JSON.parse(host.querySelector('pre')!.textContent!)).toEqual(session);
  });
  it('is the product without it, with its own session', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    path.now = '/crm/';
    await mount(inside);
    expect(heads()).toEqual(['Workspace', 'Records']);
    expect(host.querySelector('main')!.textContent).not.toContain(messages.en.shell.group.notice.short.more);
    expect(JSON.parse(host.querySelector('pre')!.textContent!)).toEqual(fixtureSession);
  });
});

describe('the line that says whose data this is', () => {
  it('says of every page with samples that nothing there is saved or sent', () => {
    const says = { en: 'Nothing here is saved or sent.', ar: 'لا يُحفظ أي شيء هنا ولا يُرسل.' };
    for (const locale of ['en', 'ar'] as const) for (const g of ['more', 'team'] as const) expect(messages[locale].shell.group.notice[g]).toContain(says[locale]);
  });
  it.each(['en', 'ar'] as const)('names the group of the page (%s)', async (locale) => {
    const n = messages[locale].shell.group.notice;
    for (const [url, words] of [['/records/', n.practice], ['/records/item/', n.practice], ['/settings/documents/', n.more], ['/practice/', n.practice], ['/console/audit/', n.team], ['/nobody-listed-this/', n.more]] as const) {
      path.now = url;
      await mount(<GroupNotice />, locale);
      expect(host.textContent, url).toContain(words);
      expect(await axeClean()).toEqual([]);
    }
    for (const url of ['/chat/', '/blueprint/', '/approval/', '/demo/']) {
      path.now = url;
      await mount(<GroupNotice />, locale);
      expect(host.textContent, url).toBe('');
    }
  });
});

describe('the notice block above a page', () => {
  it('ends with the line that says whose data this is, so a page that starts with a band starts below both', async () => {
    path.now = '/crm/';
    await mount(<Providers initialLocale="en"><DemoArea brand={null}><h1>page</h1></DemoArea></Providers>);
    const main = host.querySelector('main')!;
    const line = [...main.querySelectorAll('p')].filter((p) => p.textContent === messages.en.shell.group.notice.short.more);
    expect(line).toHaveLength(1);
    expect(main.firstElementChild!.contains(line[0]!)).toBe(true);
    expect(main.firstElementChild!.contains(main.querySelector('details'))).toBe(true);
    expect(await axeClean()).toEqual([]);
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
    for (const p of ['type', 'keep', 'ai'] as const) expect(host.textContent).toContain(messages.en.demo.notice[p].text);
    expect(host.textContent!.split(messages.en.shell.group.notice.team)).toHaveLength(2); // once
    expect(host.textContent).toContain('inside');
  });
  it('begins the line of a practice page with the name on the approved plan, and of no other page', async () => {
    fetched.mockImplementation(async (url: unknown) => new Response(String(url).endsWith('/company') ? '{"company":{"en":"Zebra Trading","ar":"زيبرا للتجارة"}}' : '{"signedIn":true}', { status: 200 }));
    for (const locale of ['en', 'ar'] as const) {
      const line = <Providers initialLocale={locale}><GroupNotice /></Providers>;
      path.now = '/approvals/';
      await mount(line);
      expect(host.querySelector('strong bdi')!.textContent).toBe({ en: 'Zebra Trading', ar: 'زيبرا للتجارة' }[locale]);
      expect(host.textContent).toContain(messages[locale].shell.group.notice.practice);
      path.now = '/console/';
      await mount(line);
      expect(host.textContent).toBe(messages[locale].shell.group.notice.team);
    }
  });
  it('says of its strip that customers do not see it in real use, for the visitor does see it', async () => {
    const { note, demoNote } = messages.en.console.realm;
    await mount(layout);
    expect(host.textContent).toContain(demoNote);
    expect(host.textContent).not.toContain(note);
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(layout);
    expect(host.textContent).toContain(note);
    expect(host.textContent).not.toContain(demoNote);
  });
  it('says nothing of a build or of a live system in the menu: this company runs nowhere', async () => {
    await mount(layout);
    const menu = host.querySelector('#app-nav')!.textContent!;
    expect(menu).toContain(messages.en.shell.group.heading.practice);
    for (const words of [messages.en.marks.progress.title, messages.en.marks.progress.stage.live]) expect(menu).not.toContain(words);
  });
  it('says once that the demo is busy, while a page asks it again', async () => {
    await mount(layout);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const busy = () => new Response('{"error":{"code":"busy"}}', { status: 429 });
    let answer = busy;
    fetched.mockImplementation(async () => answer());
    expect(host.textContent).not.toContain(messages.en.demo.busy);
    let asked: Promise<unknown>[] = [];
    await act(async () => { asked = [patientFetch('/a', {}), patientFetch('/b', {})]; await vi.advanceTimersByTimeAsync(BUSY_GAPS[0]!); });
    expect(host.textContent!.split(messages.en.demo.busy)).toHaveLength(2);
    expect([...host.querySelectorAll('[role=status]')].some((e) => e.textContent!.includes(messages.en.demo.busy))).toBe(true); // read out when it comes
    answer = () => new Response('{}', { status: 200 });
    await act(async () => { await vi.advanceTimersByTimeAsync(BUSY_GAPS[1]!); await Promise.all(asked); });
    expect(host.textContent).not.toContain(messages.en.demo.busy);
    vi.useRealTimers();
  });
  it('leads to the notifications by a bell with a name and no number, in the demo only', async () => {
    const bell = () => host.querySelector('header a[href^="/notifications"]');
    await mount(layout);
    expect(bell()!.getAttribute('aria-label')).toBe(messages.en.demoNotifications.title);
    expect(bell()!.textContent).toBe('');
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(layout);
    expect(bell()).toBeNull();
  });
  it('claims no sign-in check that a judge never did', async () => {
    const said = messages.en.console.session;
    await mount(layout);
    expect(host.textContent).toContain('inside');
    expect(host.textContent).not.toContain(said.mfa);
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(layout);
    expect(host.textContent).toContain(said.mfa);
  });
  it('asks nothing without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    await mount(layout);
    expect(host.textContent).toContain('inside');
    expect(host.textContent).not.toContain(messages.en.demo.notice.keep.text);
    expect(fetched).not.toHaveBeenCalled();
  });
});

describe('pages that read differently online', () => {
  // The group line above the page says whose data it is; the page adds nothing about "your" records and saves nothing.
  const online = async (node: ReactNode, locale: Locale = 'en') => mount(<SessionProvider initial={session}>{node}</SessionProvider>, locale);
  const press = (name: string) => act(async () => void [...host.querySelectorAll('button')].find((b) => b.textContent === name)!.click());
  const settle = () => act(async () => new Promise((r) => setTimeout(r, 20)));

  it('an import ends on what happened, in place of the dialog, and the focus is there', async () => {
    const m = messages.en.records;
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', ''); // the sample company; the judge's own records are in records/planData.test.tsx
    await online(<RecordPageScreen entityId="customer" page="import" />);
    const input = host.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: [Object.assign(new File([''], 'c.csv', { type: 'text/csv' }), { text: async () => 'Customer name\nTest Co\n' })] });
    await act(async () => void input.dispatchEvent(new Event('change', { bubbles: true })));
    await settle();
    for (const name of [m.import.next, m.import.next, m.confirm.confirm]) await press(name);
    await settle();
    expect(document.querySelector('[role="dialog"], [role="alertdialog"]')).toBeNull();
    expect(document.activeElement!.textContent).toBe(m.form.result.waiting_for_gateway);
    expect(fetched).not.toHaveBeenCalled();
  });
  it.each(['en', 'ar'] as const)('saving a sample setting says that nothing was saved (%s)', async (locale) => {
    const m = messages[locale];
    for (const [node, words] of [[<BrandingScreen key="b" />, m.branding], [<DocumentTemplatesScreen key="d" />, m.documents]] as const) {
      await online(node, locale);
      await settle();
      await press(words.save);
      await settle();
      expect(host.textContent).toContain(m.shell.group.notSaved);
      expect(host.textContent).not.toContain(words.saved);
    }
  });
  it.each(['en', 'ar'] as const)('the tab icon takes the sample company\'s letter (%s)', async (locale) => {
    await online(<BrandingScreen />, locale);
    await settle();
    const f = messages[locale].branding.favicon;
    expect(host.textContent).toContain(f.title);
    expect(host.textContent).not.toContain(f.noLetter);
  });
  it.each(['en', 'ar'] as const)('a staff decision is not sent, and says so without our internal words (%s)', async (locale) => {
    const f = messages[locale].console.factory;
    const c = f.actions;
    const reviewer = { staffId: 'staff-reviewer-9', roles: ['owner'] as const };
    await mount(<ReviewActions record={fixtureRequests.find((r) => actionState(r, reviewer, 'reject', 1).enabled)!} reviewer={reviewer} minTenants={1} port={fixturePort} onDone={() => undefined} />, locale);
    await press(c.reject);
    expect(host.textContent).toContain(f.stepUp.demoBody);
    expect(host.textContent).not.toMatch(/ADR-|MFA/);
    await press(f.stepUp.demoConfirm);
    await settle();
    expect(host.textContent).toContain(messages[locale].shell.group.notSaved);
    expect(host.textContent).not.toContain(c.refusedTitle);
  });
  it.each(['en', 'ar'] as const)('a sample sign-off, a sample version and a sample campaign say that nothing was saved (%s)', async (locale) => {
    const m = messages[locale];
    for (const kind of ['signed', 'published'] as const) {
      await mount(<OutcomeAlert outcome={{ kind }} />, locale);
      expect(host.textContent).toBe(m.shell.group.notSaved);
    }
    await mount(<OutcomeAlert outcome={{ kind: 'error', code: 'unavailable' }} />, locale);
    expect(host.textContent).toContain(m.console.packs.errors.unavailable);
    const send = m.emailBuilder.send;
    await mount(<Builder initial={templates[0]!} userName="Sample Person" roleIds={['owner']} />, locale);
    await press(m.emailBuilder.step.send);
    for (const [label, value] of [[send.segment, 'contacts_with_mobile'], [send.date, '2099-01-04'], [send.time, '11:00']] as const) {
      const field = document.getElementById([...host.querySelectorAll('label')].find((l) => l.textContent === label)!.htmlFor)!;
      const list = field.tagName === 'SELECT';
      await act(async () => {
        Object.getOwnPropertyDescriptor((list ? HTMLSelectElement : HTMLInputElement).prototype, 'value')!.set!.call(field, value);
        field.dispatchEvent(new Event(list ? 'change' : 'input', { bubbles: true }));
      });
    }
    await press(send.request);
    expect(host.textContent).toContain(send.cancel);
    expect(host.textContent).toContain(m.shell.group.notSaved);
    expect(host.textContent).not.toContain(send.requested);
  });
  it.each(['en', 'ar'] as const)('the sample pages say which countries and channels they have, and announce nothing for later (%s)', async (locale) => {
    const m = messages[locale];
    await mount(<ExportIndex access={accessFor(() => true, ['owner'])} />, locale);
    const tiles = [...host.querySelectorAll('article')].map((x) => x.querySelector('a')?.getAttribute('href')?.split('/').filter(Boolean).at(-1));
    const pages = readdirSync(join(__dirname, '../../app/(app)/payroll/exports'), { withFileTypes: true }).filter((f) => f.isDirectory()).map((f) => f.name);
    expect(pages.length).toBeGreaterThan(1);
    expect(tiles.sort()).toEqual(pages.sort()); // one for every file that has a page, and each one opens it
    await mount(<ConversationList allowed rows={conversations} />, locale);
    expect(host.textContent).toContain(m.inbox.sampleNotice);
    expect(host.textContent).toContain(m.inbox.demoChannels);
    await online(<DocumentTemplatesScreen />, locale);
    await settle();
    expect(host.textContent).not.toContain(m.documents.buyerVat.note);
  });
  it('the staff console says customers, in both languages', () => {
    expect(JSON.stringify(Object.values(messages.ar.console))).not.toContain('مستأجر');
    const words = (o: object): string[] => Object.values(o).flatMap((v) => (typeof v === 'string' ? [v.replace(/\{[^{}]*\}/g, '')] : words(v as object)));
    expect(words(messages.en.console).filter((w) => /tenant/i.test(w))).toEqual([]);
  });
  it('keeps the sample companies only without the switch', async () => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '');
    expect(await fixtureHomePort.overview(claims)).toBeNull();
  });
});
