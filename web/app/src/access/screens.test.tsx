// @vitest-environment jsdom
// WEB-011: the screens ask the same table as the menu and the guard. Every page is drawn here WITHOUT the guard, so what it
// shows or refuses is its own answer, and that answer has to be the table's.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, createElement, type FunctionComponent, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Providers } from '../components/Providers';
import { SessionProvider, type PlanPort } from '../components/shell/SessionProvider';
import { departmentMessages } from '../departments/messages';
import { reportMessages } from '../reports/messages';
import { fixtureSession, NEW_COMPANY, type SessionState } from '../lib/session';
import { mayOpen, pageOf } from './pages';
import { readPlan, type KnownPlan } from './plan';
import { samplePlan } from './sample';

vi.mock('next/navigation', () => ({ notFound: () => { throw new Error('not found'); }, usePathname: () => '/', useRouter: () => ({ push() {}, replace() {}, refresh() {} }), useSearchParams: () => new URLSearchParams() }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Params = Record<string, string>;
type PageFile = { default: (p: { params: Promise<Params> }) => ReactNode | Promise<ReactNode>; generateStaticParams?: () => Params[] };
const FILES = import.meta.glob<PageFile>('../app/(*)/**/page.tsx'); // the brackets of (app) would be a pattern
const nameOf = (file: string) => file.replace(/^.*\/\(app\)\/|\/page\.tsx$/g, '');
/** These have no check of their own: the guard around every page is the only one in the browser. */
const GUARD_ONLY = ['home', 'chat', 'onboarding', 'approval', 'approval/blocked', 'approval/try'];
/** Pages of the online judge demo alone, and the documents, which everybody may read and only some may change. */
const APART = ['accountant', 'approvals', 'ask', 'connections', 'documents', 'files', 'memory', 'notifications', 'practice', 'records', 'reminders', 'search', 'tools', 'settings/documents'];
const pages = Object.entries(FILES).filter(([f]) => f.includes('/(app)/')).map(([f, load]) => ({ name: nameOf(f), load }));
const asking = pages.filter((p) => !GUARD_ONLY.includes(p.name) && !APART.includes(p.name));

const plan = readPlan(samplePlan)!;
const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
let root: Root | null = null;
beforeEach(() => void vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
const clear = () => { act(() => root?.unmount()); root = null; document.body.innerHTML = ''; };
afterEach(() => { clear(); vi.unstubAllGlobals(); localStorage.clear(); });

async function draw(node: ReactNode, roles: ReadonlyArray<string>, planPort?: PlanPort, tenantId = ready.claims.tenantId) {
  clear();
  localStorage.setItem('platform.locale.v1', 'en');
  const host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
  await act(async () => root!.render(<Providers initialLocale="en"><SessionProvider initial={{ ...ready, claims: { ...ready.claims, tenantId, roles } }} planPort={planPort}>{node}</SessionProvider></Providers>));
  return host;
}
/** One example of each page: for the records one of each type. */
async function examples({ name, load }: (typeof pages)[number]) {
  const { default: Page, generateStaticParams } = await load();
  const all = generateStaticParams?.() ?? [{}];
  const some = all.filter((p, i) => all.findIndex((q) => (name.startsWith('records/') ? q.entity === p.entity : name.startsWith('departments/') ? q.dept === p.dept : true)) === i);
  return Promise.all(some.map(async (params) => ({
    address: `/${name.replace(/\[(\w+)\]/g, (_m, k: string) => params[k]!)}/`,
    // A page with parts in its address is asynchronous; any other is a component like the rest.
    node: generateStaticParams ? await Page({ params: Promise.resolve(params) }) : createElement(Page as FunctionComponent),
  })));
}
/** The screens with figures say that there is nothing for these roles; every other one marks its answer. */
const NOTHING = [reportMessages.en.list.empty, departmentMessages.en.empty];
const refuses = (host: Element) => host.querySelector('[data-page-state="error"]') !== null || NOTHING.some((n) => host.textContent!.includes(n));

const PEOPLE = [['owner'], ['general_manager'], ['sales_rep'], ['warehouse_keeper'], ['accountant'], ['owner', 'sales_rep'], ['accountant', 'sales_rep'], ['nobody'], []];

describe('a screen without the guard around it', () => {
  it.each(asking.map((p) => [p.name, p] as const))('%s answers as the table does, for every role', async (_name, page) => {
    for (const { address, node } of await examples(page)) {
      for (const roles of PEOPLE) expect(refuses(await draw(node, roles)), `${address} as ${roles.join('+') || 'no role'}`).toBe(!mayOpen(plan, roles, address));
    }
  });
  it.each(asking.map((p) => [p.name, p] as const))('%s stays closed without a plan that can be read', async (_name, page) => {
    for (const { address, node } of await examples(page)) expect(refuses(await draw(node, ['owner'], { now: () => null })), address).toBe(true);
  });
});

describe('a company with other names for its roles', () => {
  const NAMES: Record<string, string> = { owner: 'boss', sales_rep: 'shop', accountant: 'books' };
  const renamed = (v: unknown, key = ''): unknown =>
    typeof v === 'string' ? (key === 'function' || !Object.hasOwn(NAMES, v) ? v : NAMES[v]) :
    Array.isArray(v) ? v.map((x) => renamed(x)) :
    typeof v === 'object' && v !== null ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, renamed(x, k)])) : v;
  const other = readPlan(renamed(samplePlan))!;
  // The records, the figures and the plan page show sample data that names the roles of the sample company.
  const modules = asking.filter((p) => !/^(records|departments|reports|blueprint)/.test(p.name));
  it.each(modules.map((p) => [p.name, p] as const))('%s follows its plan and knows no role by name', async (_name, page) => {
    for (const { address, node } of await examples(page)) {
      for (const role of ['owner', 'boss', 'shop', 'books']) expect(refuses(await draw(node, [role], { now: () => other })), `${address} as ${role}`).toBe(!mayOpen(other, [role], address));
    }
  });
});

describe('the links on a page that is open', () => {
  const KNOWN: KnownPlan = plan;
  it.each(pages.filter((p) => !APART.includes(p.name) && p.name !== 'approval/try').map((p) => [p.name, p] as const))('of %s lead to pages that are open as well', async (_name, page) => {
    for (const { address, node } of await examples(page)) {
      for (const roles of PEOPLE.filter((r) => mayOpen(KNOWN, r, address))) {
        const host = await draw(node, roles);
        const to = [...host.querySelectorAll('a[href^="/"]')].map((a) => a.getAttribute('href')!.replace(/[?#].*$/, '')).filter((h) => !h.startsWith('/login'));
        expect(to.filter((h) => !mayOpen(KNOWN, roles, h)), `${address} as ${roles.join('+')}`).toEqual([]);
      }
    }
  });
});

describe('a person who may read only one of the record types of a module', () => {
  const split = Object.entries(plan.modules).flatMap(([key, m]) => Object.values(m.entities).map((entity) => [key, entity, Object.values(m.entities).filter((e) => e !== entity)] as const)).filter(([, , rest]) => rest.length > 0);
  it.each(split)('of %s, %s, finds no link to a page that is closed', async (key, entity, closed) => {
    const narrow = readPlan({ ...samplePlan, roles: samplePlan.roles.map((r) => (r.id === 'owner' ? { ...r, permissions: r.permissions.filter((p) => !closed.includes(p.entity)) } : r)) })!;
    let drawn = 0;
    for (const page of asking.filter((p) => p.name.split('/')[0] === key)) {
      for (const { address, node } of (await examples(page)).filter((x) => mayOpen(narrow, ['owner'], x.address))) {
        const to = [...(await draw(node, ['owner'], { now: () => narrow })).querySelectorAll('a[href^="/"]')].map((a) => a.getAttribute('href')!.replace(/[?#].*$/, ''));
        expect(to.filter((h) => !mayOpen(narrow, ['owner'], h)), address).toEqual([]);
        drawn += 1;
      }
    }
    // The projects open by their tasks alone.
    expect(drawn > 0, entity).toBe(entity !== 'project');
  });
  it('sees the code of the bill of materials on a work order, without a link', async () => {
    const narrow = { ...samplePlan, roles: samplePlan.roles.map((r) => (r.id === 'owner' ? { ...r, permissions: r.permissions.filter((p) => p.entity !== 'bom') } : r)) };
    const { node } = (await examples(pages.find((p) => p.name === 'manufacturing/work-orders/[id]')!))[0]!;
    const link = 'dd a[href^="/manufacturing/boms/"]';
    const code = (await draw(node, ['owner'])).querySelector(link)!.textContent!;
    const host = await draw(node, ['owner'], { now: () => narrow });
    expect(host.querySelector(link)).toBeNull();
    expect([...host.querySelectorAll('dd')].map((d) => d.textContent)).toContain(code);
  });
});

describe('the tabs of a module', () => {
  it.each([
    ['crm/leads', 'lead', '/crm/'], ['manufacturing/boms', 'bom', '/manufacturing/'], ['marketing/email', 'email_campaign', '/marketing/'],
  ])('on %s leave out a page that is closed for a person who reads only %s', async (name, entity, closed) => {
    const narrow = { ...samplePlan, roles: samplePlan.roles.map((r) => (r.id === 'owner' ? { ...r, permissions: [{ entity, actions: ['read'] }] } : r)) };
    const [{ address, node }] = await examples(pages.find((p) => p.name === name)!) as [{ address: string; node: ReactNode }];
    const linksAs = async (port?: PlanPort) => [...(await draw(node, ['owner'], port)).querySelectorAll('nav a')].map((a) => a.getAttribute('href')!.replace(/\/?$/, '/'));
    expect(await linksAs()).toEqual(expect.arrayContaining([closed, address]));
    const left = await linksAs({ now: () => narrow });
    expect(left).toContain(address);
    expect(left).not.toContain(closed);
  });
});

describe('the first owner before a plan is applied', () => {
  it('reads the draft of the plan and may decide on it', async () => {
    const { default: Page } = await FILES['../app/(app)/blueprint/page.tsx']!();
    const node = createElement(Page as FunctionComponent);
    const host = await draw(node, [], undefined, NEW_COMPANY);
    expect(refuses(host)).toBe(false);
    expect(host.querySelector('#bp-decision')).not.toBeNull();
    expect(refuses(await draw(node, ['owner'], { now: () => ({ applied: false, firstOwner: false }) }))).toBe(true);
  });
});

describe('no screen has a role list of its own', () => {
  const SRC = join(__dirname, '..');
  /** Every file outside `access/` that reads the roles of the person signed in, and what for. Whether a page opens is never the reason. */
  const READERS: Record<string, string> = {
    'app/(app)/projects/page.tsx': 'which views of the module', 'app/(app)/reports/page.tsx': 'which sample figures, by the rule of the table', 'components/departments/DepartmentPage.tsx': 'the same',
    'components/blueprint/BlueprintView.tsx': 'how much of the plan a person reads', 'components/chat/ChatView.tsx': 'the examples to ask',
    'components/crm/CrmScreens.tsx': 'hidden fields', 'components/email-builder/EmailScreens.tsx': 'segments', 'components/marketing/MarketingScreens.tsx': 'segments',
    'components/payroll/PayrollScreens.tsx': 'who may approve a run', 'components/records/DemoScreens.tsx': 'fields and actions, by the tools of the plan',
    'components/home/DemoHome.tsx': 'asks the table', 'components/shell/AppShell.tsx': 'asks the table', 'components/shell/HomeView.tsx': 'asks the table', 'components/shell/PageGate.tsx': 'asks the table',
    'components/shell/RoleStart.tsx': 'asks the table', 'components/shell/SessionProvider.tsx': 'asks the table', 'components/shell/SideNav.tsx': 'asks the table', 'updates/LiveUpdates.tsx': 'asks the table, and a new feed when the roles change',
    'lib/liveData.ts': 'a new page when the roles change', 'lib/session.ts': 'the session itself',
  };
  // Our own team's console has its own session and its own roles (console/access.ts): no company's plan speaks about them.
  const STAFF = /^(app\/\(staff\)|console|components\/console|factory|components\/factory|packpublish|components\/packpublish)\//;
  const sources = readdirSync(SRC, { recursive: true, encoding: 'utf8' }).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f) && !f.startsWith('access/') && !STAFF.test(f));
  const reads = (text: string) => /\bcallerOf\b|\b(claims|c)\??\.roles\b|\{[^}]*\broles\b[^}]*\}\s*[=:][^;\n]*[cC]laims\b/.test(text.replace(/^\s*(\/\/|\*|\/\*).*$/gm, ''));
  it('and only the files listed here read the roles of the person signed in', () => {
    expect(sources.length).toBeGreaterThan(200);
    expect(sources.filter((f) => reads(readFileSync(join(SRC, f), 'utf8'))).sort()).toEqual(Object.keys(READERS).sort());
  });
  it('and every page of the signed-in area has its line in the table', () => {
    for (const p of pages) expect(pageOf(`/${p.name.replace(/[[\]]/g, '')}/`), p.name).toBeDefined();
  });
});
