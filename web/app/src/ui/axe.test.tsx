// @vitest-environment jsdom
// QA-014: automated axe-core run (WCAG 2 A and AA tags) on real screens in LTR and RTL. Server-render each screen, load it into jsdom, run axe.
// jsdom has no layout or paint, so colour contrast and anything needing geometry is not covered here (see docs/specs/qa-014-accessibility-audit.md).
import { describe, expect, it } from 'vitest';
import axe from 'axe-core';
import { renderToString } from 'react-dom/server';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactElement } from 'react';
import { directionOf, messages, type Locale } from '../i18n';
import { LoginForm } from '../components/auth/LoginForm';
import { ResetRequestForm } from '../components/auth/ResetRequestForm';
import { ResetConfirmForm } from '../components/auth/ResetConfirmForm';
import { Providers } from '../components/Providers';
import { Preview } from '../components/Preview';
import { DepartmentsMessages, HomeView } from '../components/departments/DepartmentsView';
import { fixtureHomes } from '../departments/fixture';
import { AppShell } from '../components/shell/AppShell';
import { HomeView as ShellHome } from '../components/shell/HomeView';
import { RecordFormScreen, RecordListScreen } from '../components/shell/RecordScreens';
import { SessionProvider } from '../components/shell/SessionProvider';
import { ConfirmWrite } from '../components/records/ConfirmWrite';
import { ExportDialog } from '../components/records/ExportDialog';
import { ImportWizard } from '../components/records/ImportWizard';
import { RecordList, RecordListSkeleton } from '../components/records/RecordList';
import { ChatScreen } from '../components/chat/ChatScreen';
import { createFakePort, type Script } from '../chat/fake';
import { fixtureScript } from '../chat/fixture';
import { BlueprintView } from '../components/blueprint/BlueprintView';
import { ReportsMessages, ReportsView } from '../components/reports/ReportsView';
import { fakePort } from '../reports/fixture';
import { fixtureData } from '../records/fixture/rows';
import { AuditViewer } from '../components/console/AuditViewer';
import { ConsoleProvider, type ConsoleProviderProps } from '../components/console/ConsoleProvider';
import { ConsoleShell } from '../components/console/ConsoleShell';
import { GrantsScreen } from '../components/console/GrantsScreen';
import { TenantList } from '../components/console/TenantList';
import { fixtureData as consoleData, FIXTURE_NOW, fixtureStaffClaims } from '../console/fixture';
import { placeholderPort, type SupportGrantPort } from '../console/port';
import { fixtureSession, type SessionState } from '../lib/session';
import { moreScreens } from './axe.screens';
import { machineWords } from './machineWords';

const screens: [string, (locale: Locale) => ReactElement][] = [
  ['login', () => <LoginForm />],
  ['reset request', () => <ResetRequestForm />],
  ['reset confirm', () => <ResetConfirmForm />],
  ['component preview', (l) => <Providers initialLocale={l}><Preview /></Providers>],
  ...fixtureHomes.map((h): [string, (locale: Locale) => ReactElement] => [`department ${h.id}`, () => <DepartmentsMessages><HomeView home={h} linkable={['sales_order', 'sales_invoice', 'customer', 'item']} /></DepartmentsMessages>]),
];

const audit = (more: axe.RunOptions['rules'] = {}) =>
  axe.run(document.body, {
    runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    rules: { 'color-contrast': { enabled: false }, region: { enabled: false }, ...more },
  });
const listed = (res: axe.AxeResults) => res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`);
const page = (locale: Locale) => {
  document.documentElement.lang = locale;
  document.documentElement.dir = directionOf(locale);
  document.title = 'Seshna';
};

const run = async (locale: Locale, node: ReactElement) => {
  const html = renderToString(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      {node}
    </NextIntlClientProvider>,
  );
  page(locale);
  document.body.innerHTML = `<main>${html}</main>`;
  return audit();
};

describe.each(['ar', 'en'] as const)('axe on real screens in %s', (locale) => {
  it.each(screens)('%s has no violations', async (_n, make) => {
    const res = await run(locale, make(locale));
    // an empty or wrong-language render must not pass: content is present, preview shows its title in the run's language, axe applied rules
    expect(document.querySelector('form, h1, h2, h3')).not.toBeNull();
    expect(res.passes.length).toBeGreaterThan(3);
    if (_n === 'component preview') expect(document.body.textContent).toContain(messages[locale].preview.components.datePicker.title);
    expect(listed(res)).toEqual([]);
  });
});

it('catches a real violation (control: an input with no label)', async () => {
  const res = await run('en', <input type="text" />);
  expect(res.violations.map((v) => v.id)).toContain('label');
});

// Shell, records, chat, blueprint and reports: mounted in the browser DOM so effect-loaded data and opened states are audited.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
window.matchMedia ??= ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
window.scrollTo = () => {};

const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
const as = (...roles: string[]): SessionState => ({ ...ready, claims: { ...ready.claims, roles } });
const owner = { roleIds: ['owner'] };

const find = <T extends Element = HTMLElement>(selector: string): T => {
  const el = document.querySelector<T>(selector);
  if (!el) throw new Error(`no element for ${selector}`);
  return el;
};
const click = (selector: string) => act(async () => find(selector).click());
// React tracks the value itself, so set it through the native setter before the event.
const fill = (selector: string, value: string) =>
  act(async () => {
    const el = find<HTMLInputElement>(selector);
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value')!.set!.call(el, value);
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }));
  });
const say = (text: string, mode?: string) => async () => {
  if (mode) await click(`input[name="chat-mode"][value="${mode}"]`);
  await fill('#chat-input', text);
  await act(async () => void find('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
};
const upload = (csv: string) => async () => {
  const input = find<HTMLInputElement>('input[type="file"]');
  const file = new File([csv], 'customers.csv', { type: 'text/csv' });
  Object.defineProperty(file, 'text', { value: async () => csv });
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  await act(async () => void input.dispatchEvent(new Event('change', { bubbles: true })));
};
/** The import step buttons come in Back, Next order; the last one moves forward. */
const forward = async () => {
  const buttons = [...document.querySelectorAll<HTMLButtonElement>('button')];
  await act(async () => buttons[buttons.length - 1]!.click());
};

export type Screen = {
  name: string;
  node: (locale: Locale) => ReactElement;
  /** Must exist after the steps: proof that the named state is what was audited. */
  shows: string;
  /** A message that must be on the screen, where the selector alone would also match a neighbouring state. */
  says?: (locale: Locale) => string;
  steps?: () => Promise<void>;
  session?: SessionState;
  /** The shell renders its own main landmark; other screens are wrapped in one. */
  shell?: boolean;
  /** A document in the other language is the content, so the letter count does not tell the run's language. */
  bilingual?: boolean;
  /** Must hold keyboard focus after the steps. */
  focused?: string;
};

const inShell = (name: string, shows: string, node: ReactElement, extra: Partial<Screen> = {}): Screen => ({
  name, shows, shell: true, node: () => <AppShell>{node}</AppShell>, ...extra,
});
const plain = (name: string, shows: string, node: ReactElement, extra: Partial<Screen> = {}): Screen => ({ name, shows, node: () => node, ...extra });
const chat = (name: string, shows: string, steps?: () => Promise<void>, script: Script = fixtureScript): Screen => ({
  name, shows, steps, node: () => <ChatScreen port={createFakePort(script)} roles={['owner']} />,
});
const reports = (name: string, shows: string, extra: Partial<Screen> = {}, port = () => fakePort(['owner'])): Screen => {
  const made = new Map<Locale, ReturnType<typeof fakePort>>(); // one port per run: a new one each render would reload forever
  return {
    name, shows, ...extra,
    node: (l) => {
      if (!made.has(l)) made.set(l, port());
      return <ReportsMessages><ReportsView port={made.get(l)!} /></ReportsMessages>;
    },
  };
};

const CSV = 'customer_name,phone,vat_number\nSample Trading Co,+966500000001,300000000000003\n,+966500000002,\n';

const appScreens: Screen[] = [
  inShell('shell home', 'ul[aria-labelledby="kpi-title"]', <ShellHome />),
  inShell('shell home without access', 'section[aria-labelledby="home-title"] > header + [role="status"]', <ShellHome />, { session: as() }),
  inShell('shell loading', '[role="status"]', <p />, { session: { status: 'loading' } }),
  inShell('shell signed out', 'a[href="/login/"]', <p />, { session: { status: 'signedOut' } }),
  inShell('shell session error', '[role="alert"] button', <p />, { session: { status: 'error' } }),
  inShell('shell drawer open', '#app-nav[data-open="true"]', <ShellHome />, { steps: () => click('header button[aria-controls="app-nav"]') }),
  inShell('shell workspace list open', '[role="listbox"]:not([hidden])', <ShellHome />, { steps: () => click('header button[aria-haspopup="listbox"]') }),
  inShell('shell user menu open', 'header [role="group"] select', <ShellHome />, { steps: () => click('header button[aria-label][aria-expanded]:not([aria-haspopup])') }),
  inShell('record list in shell', 'table tbody tr', <RecordListScreen entityId="sales_order" />),
  inShell('record form in shell', '#record-form input', <RecordFormScreen entityId="customer" recordId="CUST-001" />),
  plain('record list skeleton', '[aria-busy="true"]', <RecordListSkeleton />),
  plain('record list with no matches', '[role="search"] + div > p + p + button', <RecordList data={fixtureData} entityId="sales_order" caller={owner} initialQuery={{ search: 'zzzz' }} />),
  plain('record list denied', '[role="alert"]', <RecordList data={fixtureData} entityId="sales_order" caller={{ roleIds: [] }} />),
  plain('record new', '#record-form input', <RecordFormScreen entityId="customer" />),
  plain('record document with lines', '#record-details', <RecordFormScreen entityId="sales_order" recordId="SO-00001" />),
  plain('record confirm dialog', '[role="dialog"]', <ConfirmWrite actionLabel="Submit" entityLabel="Sales order" recordId="SO-00001" risk="R2" sensitive
    changes={[{ fieldId: 'order_date', label: 'Order date', before: '2026-03-01', after: '2026-03-02' }]} onConfirm={() => {}} onCancel={() => {}} />),
  plain('export', 'table tbody tr', <ExportDialog data={fixtureData} entityId="customer" caller={owner} />),
  plain('import upload', 'input[type="file"]', <ImportWizard data={fixtureData} entityId="customer" caller={owner} />),
  plain('import mapping', 'li[aria-current="step"]:nth-child(2)', <ImportWizard data={fixtureData} entityId="customer" caller={owner} />, { steps: upload(CSV) }),
  plain('import preview', 'li[aria-current="step"]:nth-child(3)', <ImportWizard data={fixtureData} entityId="customer" caller={owner} />, {
    steps: async () => { await upload(CSV)(); await forward(); },
  }),
  plain('import confirm', 'li[aria-current="step"]:nth-child(4)', <ImportWizard data={fixtureData} entityId="customer" caller={owner} />, {
    steps: async () => { await upload(CSV)(); await forward(); await forward(); },
  }),
  chat('chat empty', 'ul[aria-label] button'),
  chat('chat answer with sources', 'ol[aria-live] a', say('open sales orders')),
  chat('chat confirmation', '[aria-live="polite"][aria-atomic="false"] button', say('change the order date', 'act')),
  chat('chat approval waiting', '[data-kind="approval"] a', say('send it for approval')),
  chat('chat clarifying question', '[aria-live="polite"][aria-atomic="false"] > [role="note"]', say('ab')),
  chat('chat error', '[role="alert"]', say('hello there'), () => [{ type: 'run_error', code: 'network' }]),
  plain('blueprint owner', '#bp-price table', <BlueprintView />),
  plain('blueprint approval step', '#bp-decision fieldset input', <BlueprintView />, { steps: () => click('#bp-decision button') }),
  plain('blueprint department view', '#bp-roles', <BlueprintView />, { session: as('sales_rep') }),
  plain('blueprint without access', 'section[aria-labelledby="bp-title"] > h1 + [role="status"]', <BlueprintView />, { session: as('nobody') }),
  reports('report table', 'table tbody tr'),
  reports('report dashboard', 'section ul h3', { steps: () => click('nav li:nth-child(2) button') }),
  reports('reports none visible', '[role="status"], [role="alert"]', {}, () => fakePort([])),
  reports('report run refused', '[role="alert"] button', {}, () => fakePort(['owner'], { monthly_sales: { ok: false, code: 'network' } })),
];

// Console (staff back office): every screen inside its shell, on a fixed clock.
const staffData = consoleData(FIXTURE_NOW);
const rejecting: SupportGrantPort = { ...placeholderPort, auditView: async () => Promise.reject(new Error('audit down')) };
const waiting: SupportGrantPort = { ...placeholderPort, auditView: () => new Promise<void>(() => {}) };
const entryRefused: SupportGrantPort = { ...placeholderPort, auditView: async (s) => (s === 'tenant_banner' ? Promise.reject(new Error('audit down')) : undefined) };
const staff = (name: string, shows: string, node: ReactElement, props: Partial<ConsoleProviderProps> = {}, steps?: () => Promise<void>): Screen => ({
  name: `console ${name}`, shows, steps, shell: true,
  node: () => (
    <ConsoleProvider now={FIXTURE_NOW} data={staffData} {...props}>
      <ConsoleShell>{node}</ConsoleShell>
    </ConsoleProvider>
  ),
});
const rows = 'main tbody th[scope="row"]';
const emptyRow = 'main tbody td[colspan]';
const failed = 'main [role="alert"]';
const pending = 'main p[role="status"]';
const banner = 'main [role="status"] [role="timer"]';
const enter = () => click('main tbody button');
/** The grant for tenant A runs out 2100 seconds after FIXTURE_NOW. */
const inTenant = (left: number): Partial<ConsoleProviderProps> => ({ now: FIXTURE_NOW + 2100 - left, initialTenantId: 'tenant-fixture-a' });
const sendRequest = () => act(async () => void find('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
const validRequest = async () => {
  await fill('main form select', 'tenant-fixture-a');
  await fill('main form input:not([inputmode]):not([type="checkbox"])', 'Check a report');
  await click('main form input[type="checkbox"]');
  await sendRequest();
};
const fullQueue = { ...staffData, grants: Array.from({ length: 5 }, (_, i) => ({ ...staffData.grants[1]!, grantId: `p-${i}`, staffId: 'staff-fixture-1', tenantId: 'tenant-fixture-a' })) };

const consoleScreens: Screen[] = [
  staff('denied', 'main [role="alert"] p', <TenantList />, { claims: null }),
  staff('tenants', rows, <TenantList />),
  staff('tenants empty', emptyRow, <TenantList />, {}, () => fill('main input[type="search"]', 'zzzz')),
  staff('tenants audit pending', pending, <TenantList />, { port: waiting }),
  staff('tenants audit failed', failed, <TenantList />, { port: rejecting }),
  staff('tenant entry refused', failed, <TenantList />, { port: entryRefused }, enter),
  staff('tenant entered', banner, <TenantList />, {}, enter),
  staff('grant banner low', 'main [role="status"] p + p + p', <TenantList />, inTenant(300)),
  { ...staff('grant banner critical', 'main [role="status"] p + p + p', <TenantList />, inTenant(30)), says: (l) => messages[l].console.banner.critical },
  staff('grants', 'main form + section tbody th', <GrantsScreen />),
  staff('grants empty', emptyRow, <GrantsScreen />, { data: { ...staffData, grants: [] } }),
  staff('grants without request right', 'main header + section', <GrantsScreen />, { claims: { ...fixtureStaffClaims, roles: ['security'] } }),
  staff('grants form errors', '#g-scope-err', <GrantsScreen />, {}, async () => {
    await fill('main form input[inputmode="decimal"]', '0');
    await sendRequest();
  }),
  staff('grants pending cap', 'main form > [role="alert"]', <GrantsScreen />, { data: fullQueue }, validRequest),
  staff('grants request not sent', 'main header + [role="status"]', <GrantsScreen />, {}, validRequest),
  staff('grants audit pending', pending, <GrantsScreen />, { port: waiting }),
  staff('grants audit failed', failed, <GrantsScreen />, { port: rejecting }),
  staff('audit', rows, <AuditViewer />),
  staff('audit empty', emptyRow, <AuditViewer />, { data: { ...staffData, audit: [] } }),
  staff('audit pending', pending, <AuditViewer />, { port: waiting }),
  staff('audit failed', failed, <AuditViewer />, { port: rejecting }),
];

describe.each(['ar', 'en'] as const)('axe on app screens in %s', (locale) => {
  const all: (Screen & { strict?: boolean })[] = [...appScreens, ...consoleScreens, ...moreScreens({ plain, staff, click, fill, find })];
  it.each(all)('$name has no violations', async ({ name, node, shows, says, steps, session, shell, strict, bilingual, focused }) => {
    window.localStorage.clear();
    page(locale);
    document.body.innerHTML = '';
    const host = document.createElement(shell ? 'div' : 'main');
    document.body.append(host);
    const root = createRoot(host);
    try {
      await act(async () => root.render(
        <Providers initialLocale={locale}>
          <SessionProvider initial={session}>{node(locale)}</SessionProvider>
        </Providers>,
      ));
      await steps?.();
      expect(document.querySelector(shows)).not.toBeNull();
      if (says) expect(document.body.textContent).toContain(says(locale));
      // the screen is in the run's language, not an empty or default-locale render (both carry some text of the other one)
      const text = document.body.textContent ?? '';
      const arabic = text.match(/[\u0600-\u06FF]/g)?.length ?? 0;
      const latin = text.match(/[A-Za-z]/g)?.length ?? 0;
      if (bilingual) expect(document.documentElement.lang).toBe(locale);
      else if (locale === 'ar') expect(arabic).toBeGreaterThan(10);
      else expect(latin).toBeGreaterThan(arabic);
      const ownFile = name === 'import mapping' ? ['customer_name', 'vat_number'] : []; // the headings of the file that was chosen
      expect(machineWords(document.body), 'a code where a person expects a name').toEqual(ownFile);
      // The later screens also hold heading levels to no skips and leave nothing for review.
      const res = await audit(strict ? { 'heading-order': { enabled: true }, 'empty-heading': { enabled: true } } : {});
      expect(res.passes.length).toBeGreaterThan(3);
      expect(listed(res)).toEqual([]);
      if (focused) expect(document.activeElement?.matches(focused), `focus on ${document.activeElement?.outerHTML.slice(0, 80)}`).toBe(true);
      if (strict) expect(document.querySelectorAll('h1').length).toBeLessThanOrEqual(1);
      // jsdom has no canvas, so axe cannot finish label-content-name-mismatch: the same rule (2.5.3) is checked here.
      for (const el of strict ? document.querySelectorAll('a[aria-label], button[aria-label]') : []) {
        expect(el.getAttribute('aria-label')?.toLowerCase()).toContain(el.textContent!.trim().toLowerCase());
      }
      if (strict || name.startsWith('console ')) expect(res.incomplete.map((r) => r.id).filter((id) => id !== 'label-content-name-mismatch')).toEqual([]);
    } finally {
      act(() => root.unmount());
    }
  });
});
