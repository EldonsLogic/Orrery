// WEB-011: every role against every page file of the signed-in area, with the answers written out, and the cases that
// must open nothing.
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { messages } from '../i18n';
import { accessGivers, mayOpen, menuFor, opensOverview, pageOf, PAGES, waitsForLimit } from './pages';
import { readAnswer, readPlan, type AccessPlan, type KnownPlan } from './plan';
import { samplePlan } from './sample';

vi.mock('next/navigation', () => ({ notFound: () => { throw new Error('not found'); }, usePathname: () => '/', useRouter: () => ({}), useSearchParams: () => new URLSearchParams() }));
afterEach(() => vi.unstubAllEnvs());

const ROLES = ['owner', 'general_manager', 'sales_rep', 'warehouse_keeper', 'accountant'] as const;
const ALL = [...ROLES], NONE: string[] = [], OWNER = ['owner'];
const SELL = ['owner', 'sales_rep'], FIN = ['owner', 'accountant'], BOOKS = ['owner', 'sales_rep', 'accountant'];

/** Page file under app/(app) -> the addresses tried and the roles they open for. A new page has to be added here and in pages.ts. */
const EXPECTED: Record<string, Array<[address: string, roles: ReadonlyArray<string>]>> = {
  'home': [['/home/', ALL]],
  'chat': [['/chat/', ALL]],
  'departments/[dept]': [['/departments/sales/', FIN], ['/departments/purchasing/', FIN], ['/departments/inventory/', OWNER], ['/departments/accounting/', FIN], ['/departments/hr/', NONE]],
  'reports': [['/reports/', FIN]],
  'crm': [['/crm/', SELL]],
  'crm/leads': [['/crm/leads/', SELL]],
  'crm/leads/[id]': [['/crm/leads/lead-1/', SELL]],
  'crm/opportunities/[id]': [['/crm/opportunities/opp-1/', SELL]],
  'inbox': [['/inbox/', OWNER]],
  'inbox/[id]': [['/inbox/c1/', OWNER]],
  'marketing': [['/marketing/', OWNER]],
  'marketing/campaigns/[id]': [['/marketing/campaigns/c1/', OWNER]],
  'marketing/consent': [['/marketing/consent/', OWNER]],
  'marketing/segments': [['/marketing/segments/', OWNER]],
  'marketing/email': [['/marketing/email/', OWNER]],
  'marketing/email/[id]': [['/marketing/email/t1/', OWNER]],
  'projects': [['/projects/', SELL]],
  'manufacturing': [['/manufacturing/', OWNER]],
  'manufacturing/boms': [['/manufacturing/boms/', OWNER]],
  'manufacturing/boms/[id]': [['/manufacturing/boms/b1/', OWNER]],
  'manufacturing/work-orders/[id]': [['/manufacturing/work-orders/w1/', OWNER]],
  'payroll': [['/payroll/', FIN]],
  'payroll/runs/[id]': [['/payroll/runs/r1/', FIN]],
  'payroll/runs/[id]/payslips/[employee]': [['/payroll/runs/r1/payslips/e1/', FIN]],
  'payroll/exports': [['/payroll/exports/', FIN]],
  'payroll/exports/egypt-forms': [['/payroll/exports/egypt-forms/', FIN]],
  'payroll/exports/qatar-wps': [['/payroll/exports/qatar-wps/', FIN]],
  'payroll/exports/saudi-mudad': [['/payroll/exports/saudi-mudad/', FIN]],
  'payroll/exports/uae-wps': [['/payroll/exports/uae-wps/', FIN]],
  'blueprint': [['/blueprint/', ALL]],
  'approval': [['/approval/', OWNER]],
  'approval/blocked': [['/approval/blocked/', OWNER]],
  'approval/try': [['/approval/try/', OWNER]],
  'onboarding': [['/onboarding/', OWNER]],
  'settings/users': [['/settings/users/', OWNER]],
  'settings/branding': [['/settings/branding/', OWNER]],
  'settings/documents': [['/settings/documents/', OWNER]],
  // The sample tools give the general manager no record type; a real plan generates them from its own roles.
  'records/[entity]': [['/records/customer/', BOOKS], ['/records/item/', SELL], ['/records/sales_order/', BOOKS], ['/records/sales_invoice/', FIN], ['/records/sales_order_item/', NONE], ['/records/salary/', NONE]],
  'records/[entity]/[id]': [['/records/customer/C-1/', BOOKS], ['/records/customer/new/', SELL], ['/records/item/new/', OWNER], ['/records/sales_invoice/new/', ['accountant']]],
  'records/[entity]/import': [['/records/customer/import/', SELL], ['/records/sales_order/import/', SELL]],
  'records/[entity]/export': [['/records/customer/export/', BOOKS], ['/records/sales_invoice/export/', FIN]],
};
/** Open for the first owner while the company has no applied plan (Eldon's answer of 2026-12-31, ADR-0159). */
const BEFORE_PLAN = ['/home/', '/chat/', '/blueprint/', '/approval/', '/approval/blocked/', '/approval/try/', '/onboarding/'];
/** Pages of the online judge demo alone: elsewhere they answer "not found" themselves. */
const DEMO_ONLY = ['accountant', 'approvals', 'ask', 'connections', 'documents', 'files', 'memory', 'notifications', 'practice', 'records', 'reminders', 'search', 'tools'];

const FILES = import.meta.glob<{ default: () => unknown }>('../app/(*)/**/page.tsx'); // the brackets of (app) would be a pattern
const files = Object.keys(FILES).filter((f) => f.includes('/(app)/')).map((f) => f.replace(/^.*\/\(app\)\/|\/page\.tsx$/g, '')).sort();
const plan = readPlan(samplePlan)!;
const open = (roles: ReadonlyArray<string>, address: string, p: KnownPlan = plan) => mayOpen(p, roles, address);
const everyAddress = Object.values(EXPECTED).flat();
const change = (part: Partial<AccessPlan>) => readPlan({ ...samplePlan, ...part })!;
const only = (id: string, part: object) => change({ roles: plan.roles.map((r) => (r.id === id ? { ...r, ...part } : r)) });

describe('every role on every page', () => {
  it('knows every page file, and no page that is gone', () => {
    expect([...Object.keys(EXPECTED), ...DEMO_ONLY].sort()).toEqual(files);
  });
  it.each(everyAddress)('%s opens for exactly: %s', (address, roles) => {
    expect(ROLES.filter((r) => open([r], address))).toEqual(ROLES.filter((r) => roles.includes(r)));
    expect(open([], address)).toBe(address === '/home/');
    expect(open(['nobody'], address)).toBe(address === '/home/');
    expect(open(['owner'], address, null)).toBe(address === '/home/');
    for (const held of [[], ['owner'], ['nobody']]) expect(open(held, address, 'first_owner')).toBe(BEFORE_PLAN.includes(address));
  });
  it.each(DEMO_ONLY)('/%s/ is no page outside the online demo and never in the menu', async (id) => {
    const { default: Page } = await FILES[`../app/(app)/${id}/page.tsx`]!();
    expect(() => Page()).toThrow('not found');
    for (const role of ROLES) expect(menuFor(plan, [role], 'en').flatMap((s) => s.items).some((i) => i.href === `/${id}/`)).toBe(false);
  });
  it.each(['/', '', '/crm-old/', '/homes/', '/settings/', '/settings/billing/', '/console/', '/departments/', '/records/', '/RECORDS/customer/', '/constructor/'])('%s is closed even for the owner', (address) => {
    expect(open(['owner'], address)).toBe(false);
  });
});

describe('the menu', () => {
  const menu = (roles: string[], p: KnownPlan = plan) => menuFor(p, roles, 'en').flatMap((s) => s.items.map((i) => i.id));
  it.each([
    ['owner', ['home', 'chat', 'departments', 'reports', 'crm', 'inbox', 'marketing', 'projects', 'manufacturing', 'payroll', 'blueprint', 'users', 'branding', 'documents', 'customer', 'item', 'sales_order', 'sales_invoice']],
    ['general_manager', ['home', 'chat', 'blueprint']],
    ['sales_rep', ['home', 'chat', 'crm', 'projects', 'blueprint', 'customer', 'item', 'sales_order']],
    ['warehouse_keeper', ['home', 'chat', 'blueprint']],
    ['accountant', ['home', 'chat', 'departments', 'reports', 'payroll', 'blueprint', 'customer', 'sales_order', 'sales_invoice']],
    ['nobody', ['home']],
  ])('of %s', (role, ids) => {
    expect(menu([role]).sort()).toEqual([...ids].sort());
  });
  it('offers only addresses that open, each once, with a word in both languages', () => {
    for (const roles of [...ROLES.map((r) => [r]), [...ROLES], ['sales_rep', 'accountant']]) {
      const items = menuFor(plan, roles, 'en').flatMap((s) => s.items);
      expect(new Set(items.map((i) => i.id)).size).toBe(items.length);
      for (const i of items) {
        expect(open(roles, i.href), i.href).toBe(true);
        expect(i.href.startsWith(i.under)).toBe(true);
        if (!i.label) for (const l of ['en', 'ar'] as const) expect(messages[l].shell.nav).toHaveProperty(i.id);
      }
    }
  });
  it('leads an entry to its first page that is open', () => {
    const noDeals = only('sales_rep', { permissions: [{ entity: 'lead', actions: ['read'] }] });
    expect(menuFor(noDeals, ['sales_rep'], 'en')[0]!.items.find((i) => i.id === 'crm')).toEqual({ id: 'crm', href: '/crm/leads/', under: '/crm/' });
    expect(menuFor(plan, ['accountant'], 'en')[0]!.items.find((i) => i.id === 'departments')?.href).toBe('/departments/sales/');
  });
  it('offers the approval only where a decision reaches a server', () => {
    expect(menu(['owner'])).not.toContain('approval');
    vi.stubEnv('NEXT_PUBLIC_SERVICES_URL', 'http://localhost:8787');
    expect(menu(['owner'])).toContain('approval');
    expect(menu(['general_manager'])).not.toContain('approval');
    expect(menu([], 'first_owner')).toEqual(['home', 'onboarding', 'chat', 'blueprint', 'approval']);
  });
  it('offers the people to everybody signed in on the real port, where the server decides, but not without a plan', () => {
    vi.stubEnv('NEXT_PUBLIC_MEMBERS_LIVE', '1');
    for (const roles of [['sales_rep'], ['it_admin'], []]) expect(menu(roles)).toContain('users');
    expect(menu(['owner'], null)).toEqual(['home']);
  });
});

describe('switched-off modules and narrower rights', () => {
  it.each([['crm', '/crm/leads/'], ['projects', '/projects/'], ['manufacturing', '/manufacturing/boms/'], ['marketing', '/marketing/email/'], ['inbox', '/inbox/'], ['payroll', '/payroll/']])('%s off closes %s for the owner', (key, address) => {
    expect(open(['owner'], address)).toBe(true);
    const rest = Object.fromEntries(Object.entries(plan.modules).filter(([k]) => k !== key));
    expect(open(['owner'], address, change({ modules: rest }))).toBe(false);
    expect(menuFor(change({ modules: rest }), ['owner'], 'en')[0]!.items.some((i) => i.id === key)).toBe(false);
  });
  it('a place in the list of a module grants nothing without the right to read', () => {
    expect(open(['owner'], '/crm/', only('owner', { permissions: [] }))).toBe(false);
  });
  it('a right to read grants nothing without a place in the list', () => {
    expect(open(['accountant'], '/crm/', only('accountant', { permissions: [{ entity: 'opportunity', actions: ['read'] }] }))).toBe(false);
  });
  it.each(['branch', 'warehouse', 'department', 'assigned_records', 'something_new'])('a role with the scope %s opens no records, modules or figures yet', (type) => {
    const p = only('owner', { scope: { type, values: ['x'] } });
    for (const a of ['/records/customer/', '/records/item/', '/crm/', '/reports/', '/departments/sales/', '/settings/users/', '/approval/']) expect(open(['owner'], a, p), a).toBe(false);
    expect(waitsForLimit(p, ['owner'])).toBe(true);
    expect(waitsForLimit(p, ['owner', 'accountant'])).toBe(false);
  });
  it('roles with different scopes on one record type give nothing on it, except items, which are shared', () => {
    expect(open(['owner', 'sales_rep'], '/records/customer/')).toBe(false);
    expect(open(['owner', 'sales_rep'], '/crm/')).toBe(false);
    expect(open(['owner', 'sales_rep'], '/records/item/')).toBe(true);
    expect(open(['owner', 'accountant'], '/records/customer/')).toBe(true);
  });
  it('one role that the plan does not have closes every figure (ADR-0126 item 17)', () => {
    for (const a of ['/reports/', '/departments/sales/']) expect(open(['owner', 'left_over'], a), a).toBe(false);
    expect(open(['owner', 'left_over'], '/records/customer/')).toBe(true);
  });
  it('names the roles that can give access, and shows the overview only to a role for the whole company', () => {
    expect(accessGivers(plan, 'en')).toEqual(['Owner']);
    expect(accessGivers(plan, 'ar')).toEqual(['المالك']);
    expect(accessGivers(null, 'en')).toEqual([]);
    expect(ROLES.filter((r) => opensOverview(plan, [r]))).toEqual(['owner', 'accountant']);
    expect(opensOverview(null, ['owner'])).toBe(false);
  });
});

describe('the plan', () => {
  const role = samplePlan.roles[0]!;
  it.each<[string, unknown]>([
    ['nothing', undefined], ['null', null], ['a text', 'plan'], ['a list', []], ['an empty one', {}],
    ['no modules', { ...samplePlan, modules: undefined }],
    ['a role twice', { ...samplePlan, roles: [...samplePlan.roles, role] }],
    ['a role without a scope', { ...samplePlan, roles: [{ ...role, scope: undefined }] }],
    ['an isAdmin that is no yes or no', { ...samplePlan, roles: [{ ...role, isAdmin: 'false' }] }],
    ['rights that are a text', { ...samplePlan, roles: [{ ...role, permissions: [{ entity: 'customer', actions: 'read' }] }] }],
    ['a tool twice', { ...samplePlan, tools: [...samplePlan.tools, samplePlan.tools[0]] }],
    ['a tool without roles', { ...samplePlan, tools: [{ name: 'a.b', entity: 'a', requires: {} }] }],
    ['a module that is only "true"', { ...samplePlan, modules: { crm: true } }],
    ['a report without readers', { ...samplePlan, reports: [{}] }],
  ])('%s is no plan', (_name, raw) => {
    expect(readPlan(raw)).toBeNull();
  });
});

describe('the answer about the plan', () => {
  it('is the plan, or that there is none yet and whether this person is the first owner', () => {
    expect(readAnswer(samplePlan).status).toBe('ready');
    expect(readAnswer({ applied: false, firstOwner: true })).toEqual({ status: 'none', plan: 'first_owner' });
    expect(readAnswer({ applied: false, firstOwner: false })).toEqual({ status: 'none', plan: null });
  });
  it.each<[string, unknown]>([
    ['no word on the first owner', { applied: false }], ['a text for yes', { applied: false, firstOwner: 'true' }], ['a number for no', { applied: 0, firstOwner: true }],
    ['a plan that is said to be applied but missing', { applied: true, firstOwner: true }], ['a plan and "none yet" at once', { ...samplePlan, applied: false, firstOwner: true }],
    ['the first owner alone', { firstOwner: true }], ['nothing', undefined], ['the word itself', 'first_owner'],
  ])('has failed with %s', (_name, raw) => {
    expect(readAnswer(raw)).toEqual({ status: 'failed', plan: null });
  });
});

describe('the server checks that the table names', () => {
  const root = join(__dirname, '../../../..');
  it.each([...new Set(PAGES.map((p) => p.check).filter((c): c is string => c !== null))])('%s exists', (file) => {
    expect(existsSync(join(root, file))).toBe(true);
  });
  it('names a check for these pages and says "none yet" for the others that hold company data', () => {
    expect(PAGES.filter((p) => p.menu && !p.check).map((p) => p.path)).toEqual([
      '/home/', '/onboarding/', '/crm/', '/crm/leads/', '/inbox/', '/marketing/', '/marketing/email/', '/projects/', '/manufacturing/', '/manufacturing/boms/', '/payroll/', '/blueprint/', '/settings/branding/',
    ]);
  });
  it('is asked by the layout of the signed-in area, around every page', () => {
    expect(readFileSync(join(__dirname, '../app/(app)/layout.tsx'), 'utf8')).toMatch(/<PageGate>\{children\}<\/PageGate>/);
    expect(pageOf('/crm/leads/lead-1/')?.path).toBe('/crm/leads/');
  });
});
