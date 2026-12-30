// @vitest-environment jsdom
// QA-014: every screen that stands in for a page says so, so that the browser pass never counts it as that page; and the
// short tablet rail, which has no drawn tooltips, names its links on hover.
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AppError from '../../app/(app)/error';
import RootError from '../../app/error';
import GlobalError from '../../app/global-error';
import { messages } from '../../i18n';
import { PracticeState } from '../../home/PracticeState';
import { PracticeStates } from '../practice/PracticeStates';
import { ReminderCard } from '../practice/ReminderCard';
import { Providers } from '../Providers';
import { DocumentTemplatesEditor } from '../settings/documents/DocumentTemplatesScreen';
import { FactoryScreen } from '../factory/FactoryScreen';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { TenantList } from '../console/TenantList';
import type { LiveServices } from '../../lib/live';
import { TryPlanPage } from '../../approval/TryPlanPage';
import { FIXTURE_NOW } from '../../console/fixture';
import { placeholderPort } from '../../console/port';
import { DemoGate } from '../../demo/DemoArea';
import { fixturePort } from '../../factory/port';
import { DEFAULT_TEMPLATES, LoadRefused, createFakeDocumentTemplatesPort, type DocumentTemplatesPort } from '../../settings/documents/port';
import { AppShell } from './AppShell';
import { LiveApproval } from '../../approval/LiveApproval';
import { fixtureData } from '../../records/fixture/rows';
import { fixtureSession, type SessionState } from '../../lib/session';
import { TemplateScreen } from '../../modules/_template/Screen';
import { fixturePort as packPort } from '../../packpublish/port';
import { LiveBlueprint } from '../blueprint/LiveBlueprint';
import { BlueprintView } from '../blueprint/BlueprintView';
import { ChatView } from '../chat/ChatView';
import { AuditGate } from '../console/AuditGate';
import { AuditViewer } from '../console/AuditViewer';
import { ConsoleShell } from '../console/ConsoleShell';
import { GrantsScreen } from '../console/GrantsScreen';
import { CrmScreen } from '../crm/CrmScreens';
import { EmailScreen } from '../email-builder/EmailScreens';
import { InboxScreen } from '../inbox/InboxScreens';
import { ManufacturingScreen } from '../manufacturing/ManufacturingScreens';
import { MarketingScreen } from '../marketing/MarketingScreens';
import { PackPublishScreen } from '../packpublish/PackPublishScreen';
import { PayrollScreen } from '../payroll/PayrollScreens';
import { ProjectsScreen } from '../projects/ProjectsScreen';
import { ExportDialog } from '../records/ExportDialog';
import { ImportWizard } from '../records/ImportWizard';
import { RecordForm } from '../records/RecordForm';
import { RecordList } from '../records/RecordList';
import { DocumentSamples } from '../samples/DocumentSamples';
import { FileCheck } from '../samples/FileCheck';
import { SampleCases } from '../samples/SampleCases';
import { BrandingScreen } from '../settings/branding/BrandingScreen';
import { UsersScreen } from '../settings/users/UsersScreen';
import { SessionProvider } from './SessionProvider';

vi.mock('next/navigation', () => ({ usePathname: () => '/home/', useRouter: () => ({ push() {}, replace() {}, refresh() {} }) }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];
afterEach(() => { act(() => { for (const root of roots.splice(0)) root.unmount(); }); document.body.innerHTML = ''; vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const stateOf = (child: React.ReactNode) => /data-page-state="([^"]+)"/.exec(renderToString(<Providers>{child}</Providers>))?.[1];
const reset = () => {};

describe('screens that stand in for a page (QA-014)', () => {
  it('each of the three error files marks itself', () => {
    expect(stateOf(<AppError error={new Error('x')} reset={reset} />)).toBe('error');
    expect(stateOf(<RootError error={new Error('x')} reset={reset} />)).toBe('error');
    expect(renderToString(<GlobalError error={new Error('x')} reset={reset} />)).toContain('data-page-state="error"');
  });
  it('the practice pages say that they are loading, signed out or did not load', () => {
    expect(stateOf(<PracticeStates answer={null} retry={reset} />)).toBe('loading');
    expect(stateOf(<PracticeStates answer={{ kind: 'signedOut' }} retry={reset} />)).toBe('signed-out');
    expect(stateOf(<PracticeStates answer={{ kind: 'error' } as never} retry={reset} />)).toBe('error');
    expect(stateOf(<PracticeStates answer={{ kind: 'notApproved' }} retry={reset} />)).toBe('error');
    expect(stateOf(<PracticeState state={{ kind: 'notApproved' }} retry={reset} />)).toBe('error');
    for (const again of [true, false]) {
      const refused = { kind: 'refused' as const, message: { en: 'Not this plan.', ar: 'ليست هذه الخطة.' }, again };
      expect(stateOf(<PracticeStates answer={refused} retry={reset} />)).toBe('error');
      expect(stateOf(<PracticeState state={refused} retry={reset} />)).toBe('error');
    }
    expect(stateOf(<PracticeState state={{ kind: 'loading' }} retry={reset} />)).toBe('loading');
    expect(stateOf(<PracticeState state={{ kind: 'error' } as never} retry={reset} />)).toBe('error');
  });
});

function mount(shortRail: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: shortRail && query.includes('max-height: 60rem'), media: query, addEventListener() {}, removeEventListener() {} }));
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  roots.push(root);
  act(() => { root.render(createElement(Providers, null, createElement(SessionProvider, null, createElement(AppShell, null, 'x')))); });
  return [...host.querySelectorAll('a[data-label]')];
}

describe('short tablet rail', () => {
  it('names each link on hover there, and only there', () => {
    const links = mount(true);
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) expect(link.getAttribute('title')).toBe(link.getAttribute('data-label'));
    for (const link of mount(false)) expect(link.getAttribute('title')).toBeNull();
  });
});

/** Draws `child` in a browser document and waits for the answers it asks for. */
async function drawn(child: React.ReactNode) {
  const host = document.body.appendChild(document.createElement('div'));
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(<Providers initialLocale="en">{child}</Providers>); });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  return host;
}
const marksOf = (host: Element) => [...host.querySelectorAll<HTMLElement>('[data-page-state]')].map((el) => el.dataset.pageState);

describe('screens that stand in for a page once an answer came (QA-014)', () => {
  it('the demo says that it could not ask for the session', async () => {
    vi.stubGlobal('fetch', async () => new Response('not found', { status: 404 }));
    expect(marksOf(await drawn(<DemoGate>the page</DemoGate>))).toEqual(['error']);
    vi.stubGlobal('fetch', async () => Response.json({ signedIn: true }));
    const host = await drawn(<DemoGate>the page</DemoGate>);
    expect([marksOf(host), host.textContent]).toEqual([[], 'the page']);
  });
  it('"Try your plan" says that it is loading, then that it did not load', async () => {
    const services = { url: '', token: '', online: true };
    expect(stateOf(<TryPlanPage services={services} />)).toBe('loading');
    vi.stubGlobal('fetch', async () => new Response('not found', { status: 404 }));
    expect(marksOf(await drawn(<TryPlanPage services={services} />))).toEqual(['error']);
  });
  it.each([
    ['approval', LiveApproval],
    ['blueprint', (props: { services: LiveServices }) => <LiveBlueprint {...props} roles={['owner']} locale="en" />],
  ] as const)('the demo\'s %s page says that it is loading, then that the draft is not finished', async (_, Page) => {
    const page = <Page services={{ url: '', token: '', online: true }} />;
    expect(stateOf(page)).toBe('loading');
    vi.stubGlobal('fetch', async () => Response.json({ status: 'incomplete' }));
    expect(marksOf(await drawn(page))).toEqual(['error']);
  });
  it('the reminders page says that it is loading, then that it did not load; the card on the home page says neither', async () => {
    expect(stateOf(<ReminderCard heading="h1" />)).toBe('loading');
    vi.stubGlobal('fetch', async () => new Response('not found', { status: 404 }));
    expect(marksOf(await drawn(<ReminderCard heading="h1" />))).toEqual(['error']);
    expect(marksOf(await drawn(<ReminderCard />))).toEqual([]);
  });
  it('the component requests say that they did not load', async () => {
    const claims = { realm: 'staff' as const, staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    const port = { ...fixturePort, list: async () => ({ ok: false as const, code: 'unavailable' }) } as typeof fixturePort;
    const host = await drawn(<ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}><FactoryScreen port={port} /></ConsoleProvider>);
    expect(marksOf(host)).toEqual(['error']);
  });
  it('the console pages keep their title while the view is being recorded, and when it was not or the person may not look', async () => {
    const claims = { realm: 'staff' as const, staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
    const c = messages.en.console;
    for (const [screen, title] of [[<TenantList key="t" />, c.tenants.title], [<GrantsScreen key="g" />, c.grants.title], [<AuditViewer key="a" />, c.audit.title], [<PackPublishScreen key="p" />, c.packs.title]] as const) {
      for (const [mark, view] of [['loading', () => new Promise<never>(() => {})], ['error', async () => { throw new Error('x'); }]] as const) {
        const port = { ...placeholderPort, auditView: view };
        const host = await drawn(<ConsoleProvider claims={claims} currentSessionVersion={1} port={port} now={FIXTURE_NOW}>{screen}</ConsoleProvider>);
        expect([marksOf(host), [...host.querySelectorAll('h1')].map((h) => h.textContent)]).toEqual([[mark], [title]]);
        expect(host.querySelector('table, li, form, select')).toBeNull(); // the title only, no data
      }
    }
    const host = await drawn(<ConsoleProvider claims={{ ...claims, roles: ['support'] }} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}><PackPublishScreen /></ConsoleProvider>);
    expect([marksOf(host), host.querySelector('h1')?.textContent]).toEqual([['error'], c.packs.title]);
  });
  it.each([['session', 'signed-out'], ['failed', 'error']] as const)('the document templates, answer "%s": %s', async (code, mark) => {
    const port: DocumentTemplatesPort = { ...createFakeDocumentTemplatesPort(), load: async () => { throw code === 'session' ? new LoadRefused('session') : new Error('x'); } };
    expect(marksOf(await drawn(<DocumentTemplatesEditor port={port} initial={null} />))).toEqual([mark]);
  });
});

describe('document templates: a button that goes away gives its focus on (2.4.3)', () => {
  const press = async (host: Element, name: string) => {
    const button = [...host.querySelectorAll('button')].find((b) => b.textContent?.includes(name))!;
    button.focus();
    await act(async () => { button.click(); });
    expect(button.isConnected).toBe(false);
  };
  const t = messages.en.documents;
  it('"use the logo of the branding" to the logo switch', async () => {
    const saved = { version: 1, mayChange: true, settings: { ...DEFAULT_TEMPLATES, logoAssetId: 'asset-1' } };
    const host = await drawn(<DocumentTemplatesEditor port={createFakeDocumentTemplatesPort()} initial={saved} />);
    await press(host, t.logo.useBranding);
    expect((document.activeElement as HTMLInputElement).labels?.[0]?.textContent).toBe(t.logo.show);
  });
  it('"load the newest" to the title', async () => {
    const port: DocumentTemplatesPort = { ...createFakeDocumentTemplatesPort(), save: async () => ({ ok: false, code: 'conflict' }) };
    const host = await drawn(<DocumentTemplatesEditor port={port} initial={null} />);
    await act(async () => { [...host.querySelectorAll('button')].find((b) => b.textContent === t.save)!.click(); });
    await press(host, t.loadNewest);
    expect(document.activeElement).toBe(host.querySelector('h1'));
  });
});

if (fixtureSession.status !== 'ready') throw new Error('fixture');
const ready = fixtureSession;
const nobody: SessionState = { ...ready, claims: { ...ready.claims, roles: [] } };
const staff = { realm: 'staff' as const, staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
const inSession = (node: React.ReactNode, session: SessionState = nobody) => <SessionProvider initial={session}>{node}</SessionProvider>;
const inConsole = (node: React.ReactNode, claims = staff) => <ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}>{node}</ConsoleProvider>;
const caller = { ...ready.claims, roles: [], roleIds: [] } as never;

describe('refused and failed screens of the product (QA-014)', () => {
  it.each([
    ['crm', <CrmScreen view="pipeline" />],
    ['inbox', <InboxScreen />],
    ['manufacturing', <ManufacturingScreen view="workOrders" />],
    ['marketing', <MarketingScreen view="consent" />],
    ['payroll', <PayrollScreen view="runs" />],
    ['email', <EmailScreen />],
    ['blueprint', <BlueprintView />],
    ['branding', <BrandingScreen />],
    ['users', <UsersScreen />],
  ])('%s without access', async (_, node) => {
    expect(marksOf(await drawn(inSession(node)))).toEqual(['error']);
  });
  it('a record that is not there', async () => {
    expect(marksOf(await drawn(inSession(<CrmScreen view="lead" id="nope" />, ready)))).toEqual(['not-found']);
  });
  it('projects without a view, and the screen a new module is copied from', async () => {
    expect(marksOf(await drawn(<ProjectsScreen t={((k: string) => k) as never} locale="en" data={{ views: [] } as never} views={[]} />))).toEqual(['error']);
    expect(marksOf(await drawn(<TemplateScreen t={((k: string) => k) as never} allowed={false} rows={[]} />))).toEqual(['error']);
  });
  it.each([
    ['list', <RecordList data={fixtureData} entityId="customer" caller={caller} />],
    ['form', <RecordForm data={fixtureData} entityId="customer" caller={caller} />],
    ['export', <ExportDialog data={fixtureData} entityId="customer" caller={caller} />],
    ['import', <ImportWizard data={fixtureData} entityId="customer" caller={caller} />],
  ])('a record %s without access', async (_, node) => {
    expect(marksOf(await drawn(node))).toEqual(['error']);
  });
  it('the example pages whose file could not be read', async () => {
    const words = { title: 'a', intro: 'a', choose: 'a', came: 'a', did: 'a', unreadable: 'a', first: 'a' };
    for (const node of [<FileCheck data={null} />, <DocumentSamples data={null} />, <SampleCases {...words} cases={null as never} />])
      expect(marksOf(await drawn(node))).toEqual(['error']);
  });
  it('the console, refused or not yet audited', async () => {
    expect(stateOf(<AuditGate state="failed" />)).toBe('error');
    expect(stateOf(<AuditGate state="pending" />)).toBe('loading');
    expect(marksOf(await drawn(inConsole(<ConsoleShell>x</ConsoleShell>, { ...staff, mfaSatisfied: false })))).toEqual(['error']);
    const none = { ...staff, roles: ['support'] };
    expect(marksOf(await drawn(inConsole(<PackPublishScreen />, none)))).toEqual(['error']);
    expect(marksOf(await drawn(inConsole(<FactoryScreen />, none)))).toEqual(['error']);
  });
  it('pack publishing: loading, then the list refused; the requests: loading', async () => {
    const waiting = () => new Promise<never>(() => {});
    expect(marksOf(await drawn(inConsole(<PackPublishScreen port={{ ...packPort, list: waiting }} />)))).toEqual(['loading']);
    expect(marksOf(await drawn(inConsole(<FactoryScreen port={{ ...fixturePort, list: waiting }} />)))).toEqual(['loading']);
    const refused = { ...packPort, list: async () => ({ ok: false as const, code: 'unavailable' }) } as typeof packPort;
    expect(marksOf(await drawn(inConsole(<PackPublishScreen port={refused} />)))).toEqual(['error']);
  });
  it('a company the person is no longer in', async () => {
    vi.stubGlobal('matchMedia', (media: string) => ({ matches: false, media, addEventListener() {}, removeEventListener() {} }));
    expect(marksOf(await drawn(inSession(<AppShell>x</AppShell>, { ...ready, memberships: [] })))).toEqual(['error']);
  });
  it('users and branding while loading', () => {
    const port = { list: () => new Promise<never>(() => {}), load: () => new Promise<never>(() => {}) } as never;
    for (const node of [<UsersScreen portFor={() => port} />, <BrandingScreen portFor={() => port} />]) expect(stateOf(inSession(node, ready))).toBe('loading');
    expect(stateOf(<DocumentTemplatesEditor port={port} initial={null} />)).toBe('loading');
  });
  it.each([[401, 'signed-out'], [500, 'error']] as const)('the online chat, answer %s: %s', async (status, mark) => {
    vi.stubEnv('NEXT_PUBLIC_DEMO_ONLINE', '1');
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({}, { status })));
    expect(marksOf(await drawn(inSession(<ChatView />, ready)))).toEqual([mark]);
  });
  it('the live plan and its review: loading, then did not load', async () => {
    const services = { url: '', token: '', online: true };
    const nodes = [<LiveBlueprint services={services} roles={['owner']} locale="en" />, <LiveApproval services={services} />];
    for (const node of nodes) expect(stateOf(node)).toBe('loading');
    vi.stubGlobal('fetch', vi.fn(async () => new Response('not found', { status: 404 })));
    for (const node of nodes) expect(marksOf(await drawn(node))).toEqual(['error']);
  });
});
