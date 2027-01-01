// WEB-011: every role against every page file of the signed-in area, with the answers written out, and the cases that
// must open nothing.
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { messages } from '../i18n';
import { recordHref } from '../records/href';
import { accessGivers, closedToAll, homeParts, mayOpen, menuFor, METRICS, openTools, opensOverview, opensReport, pageOf, PAGES, viewsOf, waitsForLimit } from './pages';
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
  'departments/[dept]': [['/departments/sales/', FIN], ['/departments/purchasing/', NONE], ['/departments/inventory/', NONE], ['/departments/accounting/', FIN], ['/departments/hr/', NONE]],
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
  'payroll/runs/[id]/payslips/[employee]': [['/payroll/runs/r1/payslips/e1/', OWNER]],
  'payroll/exports': [['/payroll/exports/', OWNER]],
  'payroll/exports/egypt-forms': [['/payroll/exports/egypt-forms/', OWNER]],
  'payroll/exports/qatar-wps': [['/payroll/exports/qatar-wps/', OWNER]],
  'payroll/exports/saudi-mudad': [['/payroll/exports/saudi-mudad/', OWNER]],
  'payroll/exports/uae-wps': [['/payroll/exports/uae-wps/', OWNER]],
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
  'records/[entity]/export': [['/records/customer/export/', OWNER], ['/records/sales_order/export/', FIN], ['/records/sales_invoice/export/', FIN], ['/records/sales_order_item/export/', NONE]],
};
/** Open for the first owner while the company has no applied plan (both founders' answer, ADR-0159). */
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
  it('has one line for every page file, and one for a new record, which is drawn by the page of a record', () => {
    const lines = PAGES.map((p) => p.path);
    expect(new Set(lines).size).toBe(lines.length);
    expect(lines.filter((l) => l !== '/records/:entity/new/').sort()).toEqual(files.map((f) => `/${f.replace(/\[(\w+)\]/g, ':$1')}/`.replace('/departments/:dept/', '/departments/:id/')).sort());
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
  it.each([
    ['/records/customer/%6eew/', '/records/customer/new/'], ['/records/customer/%6Eew/', '/records/customer/new/'], ['/records/sales_order/%65xport/', '/records/sales_order/export/'],
    ['/%70ayroll/', '/payroll/'], ['/records/%63ustomer/', '/records/customer/'], ['/records/customer/im%70ort', '/records/customer/import/'], ['/records/customer/%43-1/', '/records/customer/C-1/'],
  ])('reads %s as the page server does, as %s', (typed, meant) => {
    expect(pageOf(typed)).toBe(pageOf(meant));
    for (const p of [plan, null, 'first_owner'] as const) for (const r of [...ROLES, 'nobody']) expect(open([r], typed, p), r).toBe(open([r], meant, p));
  });
  it.each([
    ['a part that cannot be decoded', ['/records/customer/%/', '/records/customer/%zz/', '/records/customer/%C3/', '/%E0%A4%A/']], ['an encoded slash', ['/records/customer%2Fnew/', '/records%2fcustomer/', '/records/customer/C-1%2F..%2Fexport/', '/records/customer/C-1%2F.%2F2/', '/records/customer/new%2F/', '/records/customer/%2Fnew/', '/records/customer/C%2F%2F1/', '/records/customer/C%2F1%5C2/', '/records/customer/C%2F' + 'x'.repeat(63) + '/', '/records/customer/C-1%2F1/history/', '/crm/leads/L%2F1/', '/departments/sales%2F1/', '/crm%5Cleads/', '/records/customer/..%5Cnew/']],
    ['an address encoded twice', ['/records/customer/%256eew/', '/records/customer/%2565xport/', '/%2570ayroll/', '/crm/opportunities/a%252Fb/', '/crm/opportunities/a%2541/']], ['dot parts', ['/records/customer/./', '/records/customer/../item/', '/records/customer/%2e%2e/', '/crm/%2E/', '/./home/', '/crm/opportunities/%2e%2e/', '/crm/opportunities/%2E/']],
    ['doubled slashes', ['//home/', '/records//customer/', '/records/customer//', '/home//']], ['a control character', ['/records/customer/C-1%00/', '/records/customer/new%0A/']],
    ['a word in other capitals', ['/Home/', '/records/customer/NEW/', '/records/customer/Export/', '/records/customer/%4Eew/', '/PAYROLL/', '/crm/Leads/', '/records/Customer/']],
  ])('is closed with %s', (_what, addresses) => {
    for (const a of addresses) for (const p of [plan, 'first_owner', null] as const) expect(open(['owner'], a, p), a).toBe(false);
  });
  it('a record id with a slash opens as any other record, in the address that the links write', () => {
    for (const id of ['INV/2027/001', 'A/new', 'C-1/..b']) {
      const a = recordHref('customer', id);
      expect(a).not.toContain(id);
      expect(pageOf(a)?.path, id).toBe('/records/:entity/:id/');
      for (const r of [...ROLES, 'nobody']) expect(open([r], a), r).toBe(open([r], '/records/customer/C-1/'));
    }
    expect(open(['owner'], recordHref('customer', 'INV/2027/001'))).toBe(true);
  });
  it('a record id in letters that the server does not take has no page, in its first piece and in every later one', () => {
    const MOST = 'x'.repeat(64);
    for (const id of ['C:1/2', 'C 1/2', '-C/1', '_C/1', '.C/1', '\u0639/1', 'C-1/2:3', 'C-1/2 3', 'C-1/\u0639', 'C-1/2/3;4', 'C-1/2/3\u200c', 'C:1', 'C 1', 'C-1;2', '-C', '\u0639-1', 'C-1\u200c', `${MOST}x`, 'C-1/...']) {
      expect(pageOf(recordHref('customer', id)), id).toBeUndefined();
      expect(open(['owner'], recordHref('customer', id)), id).toBe(false);
    }
    for (const id of ['C.1_a-b/2.3_c-d/4', '0/-1', 'C/_1', MOST, `C/${'x'.repeat(62)}`, 'newer', 'new-1', 'exports/1', 'C-1/export', 'C-1/index']) expect(open(['owner'], recordHref('customer', id)), id).toBe(true);
  });
  // Servers of files differ in which page they send for an address that is not written out plainly.
  it.each(everyAddress.map(([a]) => a))('no other way to write %s opens for somebody for whom the plain address is closed', (address) => {
    const at = address.slice(0, -1), cut = at.lastIndexOf('/');
    const ways = ['index.html', 'index.html/', 'index', 'INDEX.HTML', 'index.htm', 'index.txt'].map((x) => `${address}${x}`).concat(
      ['%2F', '%2Findex.html', '%2Findex.html/', '%2findex', '%2F%2e', '.', './', '...', '.html', '.html/', '.txt', '%20', ';x', ';x/', '%3Bx/', '%E2%80%8C', '%00', '%2F;x'].map((x) => `${at}${x}`),
      [`${at.slice(0, cut)}%2F${at.slice(cut + 1)}/`, `${at.slice(0, cut + 1)}${at.slice(cut + 1).toUpperCase()}%2Findex.html`, `${at.slice(0, cut + 1)}${at.slice(cut + 1).toUpperCase()}.html`]);
    const noList = change({ tools: plan.tools.filter((t) => !t.name.endsWith('.list')) });
    for (const p of [plan, noList, 'first_owner', null] as const) for (const roles of [[], ['nobody'], ...ROLES.map((r) => [r]), ['owner', 'sales_rep'], ['accountant', 'sales_rep']]) {
      if (!open(roles, address, p)) expect(ways.filter((w) => open(roles, w, p)), roles.join('+')).toEqual([]);
    }
  });
  it.each(['/', '', '/crm-old/', '/homes/', '/settings/', '/settings/billing/', '/console/', '/departments/', '/records/', '/RECORDS/customer/', '/constructor/', '/home/' + 'x/', '/chat/old/', '/crm/deals/', '/crm/leads/lead-1/edit/', '/payroll/exports/other/', '/approval/new/', '/settings/users/1/', '/records/customer/C-1/history/', '/departments/hr/', '/departments/sales/x/', '/departments/constructor/'])('%s is closed even for the owner', (address) => {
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
  it.each([['company', ['main_branch']], ['company', []], ['own_records', ['x']]])('a scope "%s" that names places beside it (%j) gives nothing, as on the server', (type, values) => {
    const p = only('owner', { scope: { type, values } });
    for (const a of ['/records/customer/', '/records/customer/export/', '/crm/', '/reports/', '/departments/sales/', '/settings/users/', '/approval/']) expect(open(['owner'], a, p), a).toBe(false);
    expect(opensOverview(p, ['owner'])).toBe(false);
  });
  it('the guide for a new company asks for an owner of the whole company', () => {
    expect(open(['owner'], '/onboarding/')).toBe(true);
    for (const scope of [{ type: 'branch', values: ['x'] }, { type: 'own_records' }]) expect(open(['owner'], '/onboarding/', only('owner', { scope }))).toBe(false);
  });
  it('roles with different scopes on one record type give nothing on it, except items, which are shared', () => {
    expect(open(['owner', 'sales_rep'], '/records/customer/')).toBe(false);
    expect(open(['owner', 'sales_rep'], '/crm/')).toBe(false);
    expect(open(['owner', 'sales_rep'], '/records/item/')).toBe(true);
    expect(open(['owner', 'accountant'], '/records/customer/')).toBe(true);
  });
  it('one role that the plan does not have closes every figure, the overview and the export (ADR-0126 item 17)', () => {
    for (const a of [...FIGURES, '/records/customer/export/']) expect([open(['owner'], a), open(['owner', 'left_over'], a)], a).toEqual([true, false]);
    expect(opensOverview(plan, ['owner', 'left_over'])).toBe(false);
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

describe('a page that no role opens', () => {
  const noCrm = change({ modules: Object.fromEntries(Object.entries(plan.modules).filter(([k]) => k !== 'crm')) });
  it.each(['/departments/purchasing/', '/departments/inventory/', '/departments/hr/'])('%s is one for everybody: the server has no figures for it', (address) => {
    for (const r of [...ROLES, 'nobody']) expect(closedToAll(plan, [r], address), r).toBe(true);
  });
  it('is told apart from a page that another role opens only for whoever can give access', () => {
    for (const [p, address] of [[noCrm, '/crm/'], [plan, '/nothing/'], [plan, '/records/salary/']] as const) {
      expect(ROLES.filter((r) => closedToAll(p, [r], address)), address).toEqual(OWNER);
    }
    for (const address of ['/crm/', '/payroll/', '/departments/sales/']) for (const r of [...ROLES, 'nobody']) expect(closedToAll(plan, [r], address), `${address} as ${r}`).toBe(false);
    expect(closedToAll(plan, ['owner', 'sales_rep'], '/crm/')).toBe(false); // closed for the two together, open for each of them
  });
  it('is not known without a plan', () => {
    for (const p of [null, 'first_owner'] as const) expect(closedToAll(p, ['owner'], '/departments/inventory/')).toBe(false);
  });
});

const FIGURES = ['/reports/', '/departments/sales/', '/departments/accounting/'];
/** Which of the figures these roles get, the overview last. */
const figures = (roles: string[], p: AccessPlan = plan) => [...FIGURES.map((a) => open(roles, a, p)), opensOverview(p, roles)];
const [ALL_FIGURES, NO_FIGURES] = [[true, true, true, true], [false, false, false, false]];
const permit = (id: string, change: (p: AccessPlan['roles'][number]['permissions'][number]) => object | null) =>
  only(id, { permissions: plan.roles.find((r) => r.id === id)!.permissions.map((p) => change(p)).filter((p) => p !== null) });

describe('the rules of the server for figures, exports and the approval', () => {
  it('a hidden field of any role closes every figure, in a record, in its rows or by the list on a field', () => {
    expect(figures(['owner'])).toEqual(ALL_FIGURES);
    expect(figures(['accountant'])).toEqual(ALL_FIGURES);
    expect(figures(['owner', 'accountant'])).toEqual(ALL_FIGURES);
    expect(figures(['owner', 'sales_rep'])).toEqual(NO_FIGURES); // a credit limit is hidden from the seller
    expect(figures(['owner'], permit('owner', (p) => (p.entity === 'item' ? { ...p, hiddenFields: ['selling_price'] } : p)))).toEqual(NO_FIGURES);
    const kept = (id: string) => change({ entities: plan.entities.map((e) => (e.id === id ? { ...e, fields: e.fields.map((f) => ({ ...f, visibleToRoles: ['accountant'] })) } : e)) });
    expect(figures(['owner'], kept('sales_order_item'))).toEqual(NO_FIGURES);
    expect(figures(['accountant'], kept('sales_order_item'))).toEqual(ALL_FIGURES);
  });
  it('a record type that the plan does not describe counts as one that hides', () => {
    expect(figures(['owner'], change({ entities: plan.entities.filter((e) => e.id !== 'item') }))).toEqual(NO_FIGURES);
  });
  it('a role for a part of the company beside one for all of it closes them too', () => {
    const p = change({ roles: plan.roles.map((r) => (r.id === 'general_manager' ? { ...r, scope: { type: 'branch', values: ['x'] } } : r)) });
    expect(figures(['owner', 'general_manager'], p)).toEqual(NO_FIGURES);
  });
  it('a figure needs the right to read every record type it counts, in one role', () => {
    const without = (entity: string) => permit('owner', (p) => (p.entity === entity ? null : p));
    expect(figures(['owner'], without('payment')).slice(0, 3)).toEqual([false, true, false]); // both sample reports hold what is owed
    expect(figures(['owner'], without('credit_note')).slice(0, 3)).toEqual([false, true, false]); // the number of orders is left
    expect(figures(['owner'], without('sales_invoice')).slice(0, 3)).toEqual([false, false, false]);
  });
  it('a record type that no role with the chat reads closes its figures once the plan hides a field from anybody', () => {
    // `canUseChatActions: false` leaves a role without tools, and the server then cannot tell what of the record type is hidden.
    const quiet = (ids: string[], hidden: boolean) => plan.roles.map((r) => ({
      ...r, ...(ids.includes(r.id) ? { canUseChatActions: false } : {}), permissions: hidden ? r.permissions : r.permissions.map(({ entity, actions }) => ({ entity, actions })) }));
    const open_ = plan.entities.map((e) => ({ ...e, fields: e.fields.map(({ id }) => ({ id })) }));
    for (const r of ['owner', 'accountant']) {
      expect(figures([r], change({ roles: quiet(['owner', 'accountant'], true) })).slice(0, 3), r).toEqual([false, false, false]);
      expect(figures([r], change({ roles: quiet(['owner', 'accountant'], false), entities: open_ })), r).toEqual(ALL_FIGURES); // nothing is hidden from anybody
      expect(figures([r], change({ roles: quiet([r], true) })), r).toEqual(ALL_FIGURES); // the other role with the chat reads the same types
    }
    const payments = quiet(['owner'], true).map((r) => (r.id === 'accountant' ? { ...r, permissions: r.permissions.filter((p) => p.entity !== 'payment') } : r));
    expect(figures(['owner'], change({ roles: payments }))).toEqual([false, true, false, true]); // what is owed counts payments
    expect(homeParts(change({ roles: quiet(['owner', 'accountant'], true) }), ['owner'])).toEqual(['stock_low', 'order_created']); // the seller reads items and orders
    expect(homeParts(change({ roles: payments }), ['owner'])).not.toContain('cash');
    expect(homeParts(change({ roles: payments }), ['owner'])).toContain('sales_month');
  });
  it('a role that the server names for no figure gets none, also with every right of the owner', () => {
    const own = plan.roles.find((r) => r.id === 'owner')!;
    const p = change({ roles: [...plan.roles, { ...own, id: 'finance_lead' }], reports: plan.reports.map((r) => ({ ...r, visibleToRoles: [...r.visibleToRoles, 'finance_lead'] })) });
    expect(figures(['finance_lead'], p).slice(0, 3)).toEqual([false, false, false]);
    expect([open(['owner'], '/departments/sales/', p), open(['finance_lead'], '/departments/sales/', p)]).toEqual([true, false]);
  });
  it('a report opens for its readers, and only if each of its figures does', () => {
    const [first] = plan.reports;
    expect(ROLES.filter((r) => opensReport(plan, [r], first!))).toEqual(['owner', 'accountant']);
    expect(opensReport(plan, ['owner'], { ...first!, metrics: [...first!.metrics, { ref: 'hr.salaries' }] })).toBe(false);
    expect(opensReport(plan, ['owner'], { ...first!, metrics: [{ ref: 'constructor' }] })).toBe(false);
    expect(opensReport(null, ['owner'], first!)).toBe(false);
  });
  it('an export needs a role of its tool, roles for the whole company alone and nothing hidden from any of them', () => {
    const a = '/records/customer/export/';
    const tool = (roles: string[]) => change({ tools: plan.tools.map((t) => (t.name === 'customer.export' ? { ...t, requires: { roles } } : t)) });
    expect(open(['owner'], a, change({ tools: plan.tools.filter((t) => t.name !== 'customer.export') }))).toBe(false); // the right alone makes no tool
    expect([open(['owner'], a, tool(['accountant'])), open(['accountant'], a, tool(['accountant'])), open(['owner', 'accountant'], a, tool(['accountant']))]).toEqual([false, true, true]);
    // The right to read in one role and the right to export in another make no export, as on the server.
    const apart = change({ tools: tool(['general_manager']).tools.map((t) => (t.name === 'customer.get' ? { ...t, requires: { roles: ['owner'] } } : t)) });
    expect([open(['owner', 'general_manager'], '/records/customer/', apart), open(['owner', 'general_manager'], a, apart)]).toEqual([true, false]);
    // The total of an invoice may be made from the credit limit that is hidden from a seller.
    expect([open(['owner'], '/records/sales_invoice/export/'), open(['owner', 'sales_rep'], '/records/sales_invoice/export/')]).toEqual([true, false]);
    const branch = change({ roles: plan.roles.map((r) => (r.id === 'general_manager' ? { ...r, scope: { type: 'branch', values: ['x'] } } : r)) });
    expect(open(['owner', 'general_manager'], a, branch)).toBe(false);
    expect(open(['owner'], a, permit('owner', (p) => (p.entity === 'customer' ? { ...p, hiddenFields: ['phone'] } : p)))).toBe(false);
    expect(open(['owner'], a, permit('owner', (p) => (p.entity === 'item' ? { ...p, hiddenFields: ['item_code'] } : p)))).toBe(false);
    expect(open(['sales_rep'], a, change({ tools: tool(['sales_rep']).tools, roles: permit('sales_rep', ({ entity, actions }) => ({ entity, actions })).roles }))).toBe(false); // own records only
    expect(open(['owner'], '/records/sales_order/export/', change({ entities: plan.entities.map((e) => (e.id === 'sales_order_item' ? { ...e, fields: [{ id: 'rate', visibleToRoles: ['accountant'] }] } : e)) }))).toBe(false);
  });
  it('the approval asks for the role with the id "owner", and for nobody who also checks or builds plans', () => {
    const boss = readPlan({ ...samplePlan, roles: plan.roles.map((r) => (r.id === 'owner' ? { ...r, id: 'boss' } : r)) })!;
    for (const a of ['/approval/', '/approval/blocked/', '/approval/try/']) {
      expect(open(['boss'], a, boss), a).toBe(false);
      expect(open(['owner'], a, only('owner', { function: 'sales' })), a).toBe(false);
      for (const other of ['team_reviewer', 'build_runner']) expect(open(['owner', other], a), a).toBe(false);
      expect(open(['owner', 'accountant'], a), a).toBe(true);
    }
  });
  it('a record page needs the right to read a record beside its own', () => {
    const p = change({ tools: plan.tools.map((t) => (t.name === 'customer.get' ? { ...t, requires: { roles: ['accountant'] } } : t)) });
    for (const a of ['/records/customer/', '/records/customer/C-1/', '/records/customer/new/', '/records/customer/import/', '/records/customer/export/']) expect([open(['owner'], a), open(['owner'], a, p)], a).toEqual([true, false]);
  });
  it('the rows of a record have no page, also with tools of their own', () => {
    const tools = ['list', 'get', 'create'].map((v) => ({ name: `sales_order_item.${v}`, entity: 'sales_order_item', requires: { roles: ['owner'] } }));
    for (const a of ['/records/sales_order_item/', '/records/sales_order_item/1/', '/records/sales_order_item/new/']) expect(open(['owner'], a, change({ tools: [...plan.tools, ...tools] })), a).toBe(false);
  });
});

describe('the rules that came from the screens', () => {
  const reads = (...entities: string[]) => entities.map((entity) => ({ entity, actions: ['read'] }));
  const lists = (key: string, roles: object) => ({ modules: { ...plan.modules, [key]: { ...plan.modules[key]!, roles } } });
  const reader = (...entities: string[]) => plan.roles.map((r) => (r.id === 'accountant' ? { ...r, permissions: reads(...entities) } : r));
  it.each([
    ['crm', { view: ['accountant'] }, ['/crm/', '/crm/leads/'], false], ['crm', { work: ['accountant'] }, ['/crm/', '/crm/leads/'], true],
    ['marketing', { work: ['accountant'], view: ['accountant'] }, ['/marketing/', '/marketing/consent/', '/marketing/email/'], false], ['marketing', { manage: ['accountant'] }, ['/marketing/', '/marketing/email/'], true],
    ['manufacturing', { view: ['accountant'] }, ['/manufacturing/', '/manufacturing/boms/'], true],
    ['inbox', { manage: ['accountant'] }, ['/inbox/', '/inbox/c1/'], false],
    ['payroll', { view: ['accountant'] }, ['/payroll/exports/', '/payroll/exports/uae-wps/', '/payroll/runs/r1/payslips/e1/'], false], ['payroll', { work: ['accountant'] }, ['/payroll/', '/payroll/exports/', '/payroll/runs/r1/payslips/e1/'], true],
  ] as const)('%s with %j opens %j: %s', (key, roles, addresses, opens) => {
    const p = change({ ...lists(key, roles), roles: reader(...Object.values(plan.modules[key]!.entities)) });
    for (const a of addresses) expect(open(['accountant'], a, p), a).toBe(opens);
  });
  it('branding and documents follow isAdmin alone, whatever the role is called or does', () => {
    for (const a of ['/settings/branding/', '/settings/documents/']) {
      expect([open(['owner'], a), open(['owner'], a, only('owner', { isAdmin: false })), open(['general_manager'], a)], a).toEqual([true, false, false]);
      const delegated = only('sales_rep', { isAdmin: true });
      expect([open(['sales_rep'], a, delegated), open(['accountant', 'sales_rep'], a, delegated), open(['accountant'], a, delegated)], a).toEqual([true, true, false]);
    }
  });
  it('the people open for an owner or an administrator, by a role for the whole company', () => {
    const a = '/settings/users/';
    expect([open(['owner'], a, only('owner', { isAdmin: false })), open(['accountant'], a, only('accountant', { isAdmin: true })), open(['accountant', 'general_manager'], a)]).toEqual([true, true, false]);
    for (const type of ['branch', 'warehouse', 'department', 'own_records', 'assigned_records']) expect(open(['owner'], a, only('owner', { isAdmin: true, scope: { type, values: [] } })), type).toBe(false);
  });
  describe('the parts of the overview', () => {
    const FIGURES_AND_CASH = ['sales_month', 'receivables', 'cash', 'awaiting_approval', 'today', 'invoice_paid', 'approved', 'drafted'];
    const ALL_PARTS = [...FIGURES_AND_CASH, 'stock_low', 'order_created'];
    const own = plan.roles.find((r) => r.id === 'owner')!;
    it('are open to the owner, and to the accountant but for the items, which that role does not read', () => {
      expect(homeParts(plan, ['owner'])).toEqual(ALL_PARTS);
      expect(homeParts(plan, ['accountant'])).toEqual([...FIGURES_AND_CASH, 'order_created']);
    });
    it('close with the right to read what they hold, one by one', () => {
      const closed = (entity: string) => { const still: string[] = homeParts(permit('owner', (p) => (p.entity === entity ? null : p)), ['owner']); return ALL_PARTS.filter((x) => !still.includes(x)); };
      expect(closed('item')).toEqual(['stock_low']);
      expect(closed('purchase_order')).toEqual(['awaiting_approval', 'approved', 'drafted']);
      expect(closed('purchase_invoice')).toEqual(['awaiting_approval', 'today', 'approved', 'drafted']);
      expect(closed('credit_note')).toEqual(['sales_month', 'receivables', 'awaiting_approval', 'approved', 'drafted']);
      expect(closed('sales_order')).toEqual(['awaiting_approval', 'today', 'approved', 'drafted', 'order_created']);
      expect(closed('sales_invoice')).toEqual(['sales_month', 'receivables', 'awaiting_approval', 'today', 'invoice_paid', 'approved', 'drafted']);
      expect(closed('payment')).toEqual(['receivables', 'cash', 'awaiting_approval', 'today', 'invoice_paid', 'approved', 'drafted']);
      const listOnly = permit('owner', (p) => ({ ...p, actions: p.actions.filter((a) => a !== 'read') }));
      for (const p of [listOnly, only('owner', { permissions: [] })]) expect([homeParts(p, ['owner']), opensOverview(p, ['owner'])]).toEqual([[], false]);
    });
    it.each([['owner', 'second_owner'], ['accounting', 'finance_lead']])('do not open by the function "%s" of a role with another id, with and without the right to read', (fn, id) => {
      for (const permissions of [[], own.permissions]) {
        const p = change({ roles: [...plan.roles, { ...own, id, function: fn, permissions }] });
        expect([homeParts(p, [id]), opensOverview(p, [id])]).toEqual([[], false]);
      }
    });
    it('are not added up from two roles', () => {
      const half = (keep: (entity: string) => boolean) => own.permissions.filter((p) => keep(p.entity));
      const p = change({ roles: plan.roles.map((r) => (r.id === 'owner' ? { ...r, permissions: half((e) => e !== 'payment') } : r.id === 'accountant' ? { ...r, permissions: half((e) => e === 'payment') } : r)) });
      expect(homeParts(p, ['owner', 'accountant'])).toEqual(['sales_month', 'cash', 'stock_low', 'order_created']);
    });
    it('are closed with an unknown role, without a role, without a plan and without the overview in the plan', () => {
      for (const [p, roles] of [[plan, ['left_over']], [plan, ['owner', 'left_over']], [plan, []], [null, OWNER], ['first_owner', OWNER], [only('owner', { homeView: { layout: 'worklist' } }), OWNER], [only('general_manager', { homeView: { layout: 'owner_overview' } }), ['general_manager']]] as const) expect(homeParts(p, roles)).toEqual([]);
    });
  });
  it('shows a view only to its own roles, and none by default', () => {
    expect(viewsOf(plan, ['owner'], 'projects')).toHaveLength(3);
    expect(viewsOf(plan, ['sales_rep'], 'projects')).toHaveLength(2);
    for (const [p, roles, key] of [[plan, ['accountant'], 'projects'], [plan, [], 'projects'], [null, OWNER, 'projects'], ['first_owner', OWNER, 'projects'], [plan, OWNER, 'crm'], [plan, OWNER, 'constructor']] as const) expect(viewsOf(p, roles, key)).toEqual([]);
  });
  it('shows no view to a role that the plan does not have, also if a view names it', () => {
    const projects = plan.modules.projects!;
    const p = change({ modules: { ...plan.modules, projects: { ...projects, views: projects.views!.map((v) => ({ ...v, visibleToRoles: ['left_over'] })) } } });
    expect(viewsOf(p, ['left_over'], 'projects')).toEqual([]);
  });
  it('takes a tool with a word of the language itself for any other tool of a record', () => {
    const odd = ['toString', 'constructor', 'submit'].map((v) => ({ name: `customer.${v}`, entity: 'customer' }));
    expect(openTools(plan, ['owner'], odd)).toEqual(odd);
    expect(openTools(plan, ['nobody'], odd)).toEqual([]);
  });
  it('leaves only the tools whose page opens', () => {
    const left = (...roles: string[]) => openTools(plan, roles, plan.tools).filter((t) => t.entity !== null).map((t) => t.name);
    expect(left('nobody')).toEqual([]);
    expect(left('warehouse_keeper')).toEqual([]);
    expect(left('sales_rep')).toEqual(expect.arrayContaining(['customer.list', 'customer.get', 'customer.create', 'item.get']));
    expect(left('sales_rep')).not.toContain('item.create');
    expect(left('sales_rep').some((n) => n.startsWith('sales_invoice.'))).toBe(false);
    expect(left('owner')).toContain('sales_invoice.export');
    expect(left('owner', 'sales_rep')).toContain('sales_invoice.get'); // a field is hidden from the seller, so there is no export
    expect(left('owner', 'sales_rep')).not.toContain('sales_invoice.export');
    // Two roles with different scopes on the customers: the invoice opens, and the way from it to the customer is gone.
    expect(left('accountant', 'sales_rep')).toContain('sales_invoice.get');
    expect(left('accountant', 'sales_rep')).not.toContain('customer.get');
    // A new customer would lead back to a list and on to a page that are both closed.
    expect(left('accountant', 'sales_rep')).not.toContain('customer.create');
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
    ['a word on the chat that is no yes or no', { ...samplePlan, roles: [{ ...role, canUseChatActions: 'false' }] }],
    ['rights that are a text', { ...samplePlan, roles: [{ ...role, permissions: [{ entity: 'customer', actions: 'read' }] }] }],
    ['a tool twice', { ...samplePlan, tools: [...samplePlan.tools, samplePlan.tools[0]] }],
    ['a tool without roles', { ...samplePlan, tools: [{ name: 'a.b', entity: 'a', requires: {} }] }],
    ['a module that is only "true"', { ...samplePlan, modules: { crm: true } }],
    ['a report without readers', { ...samplePlan, reports: [{ metrics: [{ ref: 'sales.revenue' }] }] }],
    ['a report without figures', { ...samplePlan, reports: [{ visibleToRoles: ['owner'], metrics: [] }] }],
    ['a report that does not say its figures', { ...samplePlan, reports: [{ visibleToRoles: ['owner'] }] }],
    ['hidden fields that are a text', { ...samplePlan, roles: [{ ...role, permissions: [{ entity: 'customer', actions: ['read'], hiddenFields: 'phone' }] }] }],
    ['a record type without its fields', { ...samplePlan, entities: [{ id: 'customer', kind: 'master', pluralLabels: {} }] }],
    ['a record type twice', { ...samplePlan, entities: [...samplePlan.entities, samplePlan.entities[0]] }],
    ['rows that name no record type', { ...samplePlan, entities: [{ id: 'a', kind: 'master', pluralLabels: {}, fields: [], relations: [{ kind: 'child_table' }] }] }],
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
  it('holds the same figures as the server: which there are, their departments, roles and record types', () => {
    const allowed = readFileSync(join(root, 'services/operate/readroutes/allowlist.py'), 'utf8').split('SERVED_METRICS = {')[1]!.split('}')[0]!;
    expect(Object.fromEntries([...allowed.matchAll(/"([\w.]+)": "(\w+)"/g)].map((m) => [m[1], m[2]]))).toEqual(Object.fromEntries(Object.entries(METRICS).map(([k, m]) => [k, m.department])));
    // The definitions are code, so this reads their text: a change there has to be looked at here.
    const registry = readFileSync(join(root, 'services/operate/metrics/registry.py'), 'utf8').split('def default_registry')[1]!.split('return {')[0]!;
    const words = (t: string) => [...t.matchAll(/"(\w+)"/g)].map((m) => m[1]!);
    const named: Record<string, string[]> = { sales: words(/sales = frozenset\(\{(.*?)\}\)/.exec(registry)![1]!), documents: words(/documents = \((.*?)\)/.exec(registry)![1]!) };
    const defs = registry.split('MetricDef(').slice(1).map((d) => d.replace(/\s+/g, ' '));
    expect(defs).toHaveLength(Object.keys(METRICS).length);
    for (const d of defs) {
      const m = METRICS[/^"([\w.]+)"/.exec(d)![1]!]!;
      expect(m.roles, d).toEqual(d.includes('frozenset({') ? words(/frozenset\(\{(.*?)\}\)/.exec(d)![1]!) : (expect(d).toContain('dims, sales,'), named.sales));
      const [last] = /(documents|\([^()]*\))\)[, )]*$/.exec(d.trim())!.slice(1);
      expect(m.records, d).toEqual(last === 'documents' ? named.documents : [...(last!.includes('*documents') ? named.documents! : []), ...words(last!)]);
    }
  });
  it('names a check for these pages and says "none yet" for the others that hold company data', () => {
    expect(PAGES.filter((p) => p.menu && !p.check).map((p) => p.path)).toEqual([
      '/home/', '/onboarding/', '/crm/', '/crm/leads/', '/inbox/', '/marketing/', '/marketing/email/', '/projects/', '/manufacturing/', '/manufacturing/boms/', '/payroll/', '/payroll/exports/', '/blueprint/', '/settings/branding/',
    ]);
  });
  it('is asked by the layout of the signed-in area, around every page', () => {
    expect(readFileSync(join(__dirname, '../app/(app)/layout.tsx'), 'utf8')).toMatch(/<PageGate>\{children\}<\/PageGate>/);
    expect(['/crm/leads/lead-1/', '/records/item/new/', '/records/item/I-1/', '/records/item/export/'].map((a) => pageOf(a)?.path)).toEqual(['/crm/leads/:id/', '/records/:entity/new/', '/records/:entity/:id/', '/records/:entity/export/']);
  });
});
