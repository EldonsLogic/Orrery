// WEB-011: the one table of the app's pages: which roles open each, where it stands in the menu, and which server check
// guards what it shows. The menu, the start page, the guard on every address (PageGate) and the screens themselves (useOpens)
// ask it, nothing else decides. What a screen shows inside (fields, rows, actions) keeps its own rights.
//
// It protects nothing. The pages are files that anybody can fetch, and they carry no company's data. What counts is the
// server's own check at every request, named in `check`; null means that no server route exists yet and the page shows
// samples only. No check named here is reached by a deployed web app today: there is no real session yet.
//
// The rules follow the server's. Where a rule of the server needs more than the plan says here, the table is the stricter of the
// two, but for two cases, both about links between record types, which the plan here does not tell:
// - a value made, through a link, of a record type that hides a field from somebody and that no role of the person with the chat
//   reads. The server closes the figures and the export then (toolapi/made_of.py);
// - a new record of a type that links to one the person may not read. The page opens, and the server refuses a record that names
//   one of those (`check_links` in toolapi/authorize.py).
// The rules, and where they are the stricter ones:
// - a role the plan does not have gives nothing, and there is no default role (ADR-0039 item 7);
// - a role limited to a branch, a warehouse, a department or assigned records gives nothing until the limit is built
//   (ADR-0039 item 4; SEC-024);
// - roles with different scopes on one record type give nothing on it (ADR-0153);
// - a figure covers the whole company, so only a role for the whole company opens it, one that may read every record type it
//   counts; a role that the plan does not have, or one with a hidden field anywhere, closes all of them (ADR-0126 item 17). So does,
//   for the figures that count it, a record type that no role with the chat reads, in a plan that hides any field from anybody;
// - an export is for a role that has its tool and may read a record as well, and only if every role of the caller covers the whole
//   company, the plan has all of them and no role hides a field. The server asks for the whole company only of the roles that give
//   the export, passes over a role that the plan does not have, and looks at the exported record type and what is made of a hidden value;
// - a new record and an import are for who also sees the list and the record that they lead back to;
// - document templates open only for who may change them; the server lets every member read them;
// - a record whose id starts with the name of a page has no page (`PAGE_NAME`), and neither has one whose id has an empty piece or
//   one of dots only beside a slash (`RECORD_ID`); the server takes such ids.
//
// Before a company has an applied plan there are no roles. Then only the first owner, recorded at sign-up, opens the pages
// marked `beforePlan` (both founders' answer, ADR-0159). The server states that fact; a role called "owner" is not it.
import { WAITING_RECORDS, type HomePart } from '../home/parts';
import { pick } from '../records/labels';
import { liveServices } from '../lib/live';
import { membersLive } from '../settings/users/httpPort';
import type { AccessPlan, KnownPlan, PlanRole } from './plan';

/** `ids`: every role of the caller. `held`: those that the plan has. `strange`: there is one that it does not have. */
type Who = { plan: AccessPlan; ids: ReadonlyArray<string>; held: ReadonlyArray<PlanRole>; strange: boolean };
/** `args`: what stands in the address where the path has a `:name`. */
type Rule = (who: Who, args: ReadonlyArray<string>) => boolean;

/** The scope is this word and nothing else: the server refuses one that names places beside it (`_scope` in toolapi/authorize.py). */
const only = (r: PlanRole, type: string) => r.scope.type === type && Object.keys(r.scope).length === 1;
const whole = (r: PlanRole) => only(r, 'company');
const applied = (r: PlanRole) => whole(r) || only(r, 'own_records');
const scopeKey = (r: PlanRole) => JSON.stringify([r.scope.type, [...(r.scope.values ?? [])].sort()]);
/** Their rights can be used together: one scope for all of them, and one that is applied today. */
const usable = (roles: ReadonlyArray<PlanRole>) => roles.length > 0 && roles.every(applied) && new Set(roles.map(scopeKey)).size === 1;

const anyRole: Rule = ({ held }) => held.length > 0;
const owner: Rule = ({ held }) => held.some((r) => r.function === 'owner' && whole(r));
/** The approval asks for the role with the id `owner`, and for none of the two that check or build plans (owner_approval/ports.py). */
const decides: Rule = ({ held, ids }) => held.some((r) => r.id === 'owner' && r.function === 'owner' && whole(r)) && !ids.some((id) => id === 'team_reviewer' || id === 'build_runner');
/** Branding and document templates: `isAdmin` alone, as the contract and doctemplates/core.py say. */
const admin: Rule = ({ held }) => held.some((r) => r.isAdmin === true);
const givesAccess = (r: PlanRole) => whole(r) && (r.isAdmin === true || r.function === 'owner');
/** ADR-0159 items 2 and 8: on the real port everybody signed in may ask, and the server decides. */
const people: Rule = ({ held }) => membersLive() || held.some(givesAccess);

const reads = (r: PlanRole, entity: string) => r.permissions.some((p) => p.entity === entity && p.actions.includes('read'));
/** Is a field of this record type, or of the rows inside it, kept from this role? A record type that the plan does not have counts as one that hides. */
const hides = (plan: AccessPlan, r: PlanRole, entity: string, seen: ReadonlyArray<string> = []): boolean => {
  if (seen.includes(entity)) return false;
  const e = plan.entities.find((x) => x.id === entity);
  return !e || r.permissions.some((p) => p.entity === entity && !!p.hiddenFields?.length) || e.fields.some((f) => !!f.visibleToRoles?.length && !f.visibleToRoles.includes(r.id)) ||
    (e.relations ?? []).some((x) => x.kind === 'child_table' && hides(plan, r, x.target, [...seen, entity]));
};
/** Can this person get any figure? Stricter than the server in one thing: beside a role for a part of the company there is none at all. */
const clear = ({ plan, held, strange }: Who) => !strange && held.length > 0 && held.every((r) => whole(r) && r.permissions.every((p) => !hides(plan, r, p.entity)));
/** Only a role that the chat may act for gives a tool. What of a record type without one is hidden the server cannot tell, so its figures close as soon as the plan hides any field from anybody (`_kept_back` in metrics/rights.py). Stricter than the server if no role at all has the chat: then the server gives them. */
const untold = (plan: AccessPlan, entity: string) => !plan.roles.some((r) => r.canUseChatActions !== false && reads(r, entity)) && plan.roles.some((r) => r.permissions.some((p) => hides(plan, r, p.entity)));

/** The rule for anything that shows figures of the whole company: one of these roles, and it alone may read all these record types. */
type Given = { roles: ReadonlyArray<string>; records: ReadonlyArray<string> };
const given = (who: Who, g: Given) => clear(who) && !g.records.some((e) => untold(who.plan, e)) && who.held.some((r) => g.roles.includes(r.id) && g.records.every((e) => reads(r, e)));

const DOCUMENTS = ['sales_invoice', 'credit_note'];
/** The figures that the server gives, a copy of readroutes/allowlist.py and metrics/registry.py; a test holds them together. */
export const METRICS: Readonly<Record<string, Given & { department: string }>> = {
  'sales.revenue': { department: 'sales', roles: ['owner', 'accountant'], records: DOCUMENTS },
  'sales.revenue_net': { department: 'sales', roles: ['owner', 'accountant'], records: DOCUMENTS },
  'sales.order_count': { department: 'sales', roles: ['owner', 'accountant'], records: ['sales_invoice'] },
  'finance.receivables_outstanding': { department: 'accounting', roles: ['owner', 'accountant'], records: [...DOCUMENTS, 'payment'] },
};
const figure = (who: Who, id: string) => {
  const m = Object.hasOwn(METRICS, id) ? METRICS[id]! : undefined;
  return !!m && given(who, m);
};
/** A department is there for whoever gets one of its figures; one without figures on the server is there for nobody. */
const department: Rule = (who, [id]) => Object.entries(METRICS).some(([k, m]) => m.department === id && figure(who, k));
const report = (who: Who, r: AccessPlan['reports'][number]) => who.held.some((x) => r.visibleToRoles.includes(x.id)) && r.metrics.every((m) => figure(who, m.ref));
const reports: Rule = (who) => who.plan.reports.some((r) => report(who, r));

/** By the generated tools of the plan, as toolapi/authorize.py: a role that may not read a record type gives none of its tools. */
const rolesOf = (plan: AccessPlan, entity: string | undefined, verb: string) => plan.tools.find((t) => t.name === `${entity}.${verb}` && t.entity === entity)?.requires.roles ?? [];
const record = (verb: 'list' | 'get' | 'create'): Rule => (who, [entity]) => {
  const { plan, held } = who;
  if (!plan.entities.some((e) => e.id === entity && e.kind !== 'child')) return false;
  const mine = held.filter((r) => rolesOf(plan, entity, verb).includes(r.id) && rolesOf(plan, entity, 'get').includes(r.id));
  // A new record leads back to the list and on to its own page, so both have to be open as well.
  if (verb === 'create' && !(record('list')(who, [entity!]) && record('get')(who, [entity!]))) return false;
  // Whoever may read items reads all of them (`SHARED` in toolapi/made_of.py), so their scopes need not be the same.
  return entity === 'item' && verb !== 'create' ? mine.some(applied) : usable(mine);
};
/** One role with the export tool and the right to read a record, as the server asks (`granting` in toolapi/authorize.py), for somebody who sees the list and from whom no role hides a field. */
const exported: Rule = (who, args) => record('list')(who, args) && clear(who) && who.held.some((r) => ['export', 'get'].every((verb) => rolesOf(who.plan, args[0], verb).includes(r.id)));

type List = 'manage' | 'work' | 'view';
/** The module is on, one of the caller's roles is in one of these lists of it (or in that of a view) and may read the record type. */
const inModule = (key: string, concept: string, lists: ReadonlyArray<List> = ['manage', 'work', 'view']): Rule => ({ plan, held }) => {
  const m = Object.hasOwn(plan.modules, key) ? plan.modules[key]! : undefined;
  const entity = m && Object.hasOwn(m.entities, concept) ? m.entities[concept] : undefined;
  if (!m || !entity) return false;
  const listed = m.views ? m.views.filter((v) => v.concept === concept).flatMap((v) => v.visibleToRoles) : lists.flatMap((l) => m.roles[l] ?? []);
  const readers = held.filter((r) => reads(r, entity));
  return usable(readers) && readers.some((r) => listed.includes(r.id));
};
const both = (a: Rule, b: Rule): Rule => (who, rest) => a(who, rest) && b(who, rest);
// The screens of these modules were narrower than the lists of the plan; the narrower rule counts.
const SELLERS: ReadonlyArray<List> = ['manage', 'work'];
const MANAGERS: ReadonlyArray<List> = ['manage'];
/** Payslips and export files are nothing but salaries: whoever may only view the runs does not open them. */
const salaries = inModule('payroll', 'payroll_run', ['manage', 'work']);

export type Page = {
  /** The whole address; `:name` stands for any one part. An address without a line of its own is closed, also one below a line. */
  path: string;
  opens: Rule;
  /** The file that checks the caller on the server, or null. */
  check: string | null;
  /** The menu entry it belongs to: a word of `shell.nav`. An entry leads to its first page that is open. */
  menu?: string;
  /** Where the entry may lead when the path itself is no page. */
  addresses?: ReadonlyArray<string>;
  /** The entry shows only while this is true; the address is not affected. */
  offered?: (plan: KnownPlan) => boolean;
  /** Open for the first owner while the company has no applied plan. */
  beforePlan?: true;
};

const FIGURES = 'services/operate/readroutes/core.py'; // switched off until OPR-047
const RECORDS = 'services/operate/toolapi/authorize.py';
const APPROVAL = 'services/discovery/owner_approval/flow.py';
const deals = inModule('crm', 'opportunity', SELLERS), leads = inModule('crm', 'lead', SELLERS), inbox = both(owner, inModule('inbox', 'conversation', MANAGERS));
const campaigns = inModule('marketing', 'campaign', MANAGERS), emails = inModule('marketing', 'email_campaign', MANAGERS);
const orders = inModule('manufacturing', 'work_order'), boms = inModule('manufacturing', 'bom'), payroll = inModule('payroll', 'payroll_run');
/** Pages that a link on another page leads to: no menu entry, and no server check yet. */
const inside = (opens: Rule, ...paths: string[]): Page[] => paths.map((path) => ({ path, opens, check: null }));

/** In the order of the menu. The start page is the least that anybody signed in sees. */
export const PAGES: ReadonlyArray<Page> = [
  { path: '/home/', opens: () => true, check: null, menu: 'home', beforePlan: true },
  { path: '/onboarding/', opens: owner, check: null, menu: 'onboarding', offered: (p) => p === 'first_owner', beforePlan: true }, // a guide without company data
  // The chat's check is on the person and the company; each tool it calls has its own check.
  { path: '/chat/', opens: anyRole, check: 'services/operate/agui/core.py', menu: 'chat', beforePlan: true },
  { path: '/departments/:id/', opens: department, check: FIGURES, menu: 'departments', addresses: ['sales', 'accounting'].map((id) => `/departments/${id}/`) },
  { path: '/reports/', opens: reports, check: FIGURES, menu: 'reports' },
  { path: '/crm/', opens: deals, check: null, menu: 'crm' },
  { path: '/crm/leads/', opens: leads, check: null, menu: 'crm' },
  ...inside(deals, '/crm/opportunities/:id/'), ...inside(leads, '/crm/leads/:id/'),
  { path: '/inbox/', opens: inbox, check: null, menu: 'inbox' },
  ...inside(inbox, '/inbox/:id/'),
  { path: '/marketing/', opens: campaigns, check: null, menu: 'marketing' },
  { path: '/marketing/email/', opens: emails, check: null, menu: 'marketing' },
  ...inside(campaigns, '/marketing/campaigns/:id/', '/marketing/consent/', '/marketing/segments/'), ...inside(emails, '/marketing/email/:id/'),
  { path: '/projects/', opens: inModule('projects', 'task'), check: null, menu: 'projects' },
  { path: '/manufacturing/', opens: orders, check: null, menu: 'manufacturing' },
  { path: '/manufacturing/boms/', opens: boms, check: null, menu: 'manufacturing' },
  ...inside(orders, '/manufacturing/work-orders/:id/'), ...inside(boms, '/manufacturing/boms/:id/'),
  { path: '/payroll/', opens: payroll, check: null, menu: 'payroll' },
  ...inside(payroll, '/payroll/runs/:id/'), ...inside(salaries, '/payroll/runs/:id/payslips/:employee/'),
  { path: '/payroll/exports/', opens: salaries, check: null, menu: 'payroll' },
  ...inside(salaries, '/payroll/exports/egypt-forms/', '/payroll/exports/qatar-wps/', '/payroll/exports/saudi-mudad/', '/payroll/exports/uae-wps/'),
  { path: '/blueprint/', opens: anyRole, check: null, menu: 'blueprint', beforePlan: true },
  // The decision reaches a server only against the local demo host (WEB-062), so only then does the menu offer it.
  { path: '/approval/', opens: decides, check: APPROVAL, menu: 'approval', offered: () => liveServices() !== null, beforePlan: true },
  { path: '/approval/blocked/', opens: decides, check: APPROVAL, beforePlan: true },
  { path: '/approval/try/', opens: decides, check: APPROVAL, beforePlan: true },
  { path: '/settings/users/', opens: people, check: 'services/control-plane/members/routes.py', menu: 'users' }, // no gateway serves it yet
  { path: '/settings/branding/', opens: admin, check: null, menu: 'branding' },
  { path: '/settings/documents/', opens: admin, check: 'services/operate/doctemplates/core.py', menu: 'documents' },
  { path: '/records/:entity/', opens: record('list'), check: RECORDS },
  { path: '/records/:entity/:id/', opens: record('get'), check: RECORDS },
  { path: '/records/:entity/new/', opens: record('create'), check: RECORDS },
  { path: '/records/:entity/import/', opens: record('create'), check: RECORDS },
  { path: '/records/:entity/export/', opens: exported, check: RECORDS },
  ...inside(() => false, '/records/'), // the demo's list of all record types; the product's lists are in the menu
  // Pages of the online judge demo alone (WEB-062): in every other build they answer "not found" themselves.
  ...inside(() => true, ...['accountant', 'approvals', 'ask', 'connections', 'documents', 'files', 'memory', 'notifications', 'practice', 'reminders', 'search', 'tools'].map((id) => `/${id}/`)),
];

const partsOf = (path: string) => path.split('/').filter(Boolean);
const isArg = (part: string) => part.startsWith(':');

/**
 * The parts of an address, each decoded once, as page servers read them. Null for an address that two readers may take for two
 * different pages: a part that cannot be decoded or is empty (`//`), a dot part, and a part that still holds a backslash, a percent
 * sign or a control character once it is decoded. A slash at the end changes nothing; one inside a part is for `lineOf`.
 */
const readAddress = (address: string): string[] | null => {
  const parts = address.replace(/^\//, '').replace(/\/$/, '').split('/');
  try {
    const read = parts.map(decodeURIComponent);
    // eslint-disable-next-line no-control-regex
    return read.some((x) => /^\.{0,2}$|[\\%\u0000-\u001f\u007f]/.test(x)) ? null : read;
  } catch {
    return null;
  }
};

const RECORD = '/records/:entity/:id/';
/** A record id: the letters and the length that the server takes (`ID_PATTERN` in toolapi/policy.py), and between its slashes no piece that is empty or only dots. */
const RECORD_ID = /^(?=.{1,64}$)[A-Za-z0-9][\w.-]*(\/(?!\.+(\/|$))[\w.-]+)*$/;
/** An id that starts with the name of a page beside the record (`new`, `import`, `export`) or of the list's own file, in any capitals: servers differ in which page they send for it, so it has no line. */
const PAGE_NAME = new RegExp(`^(index|${PAGES.map((p) => p.path.match(/^\/records\/:entity\/(\w+)\/$/)?.[1]).filter(Boolean).join('|')})([./]|$)`, 'i');

/**
 * The line of an address. Of two that fit, the one with more words of its own counts: `/records/item/new/` is no record. A word
 * in other capitals has no line, also where a `:name` would take it: some servers would serve the page of that word. A coded slash
 * is for a record id alone; an address with one anywhere else has no line, and neither has one with an id that is no record's.
 */
const lineOf = (address: string): { page: Page; args: string[] } | undefined => {
  const at = readAddress(address);
  if (!at) return undefined;
  const words = (p: Page) => partsOf(p.path).filter((x) => !isArg(x)).length;
  const page = PAGES.filter((p) => partsOf(p.path).length === at.length && partsOf(p.path).every((x, i) => isArg(x) || x === at[i]!.toLowerCase())).sort((a, b) => words(b) - words(a))[0];
  const clean = (x: string, i: number) => (page!.path === RECORD && i === 2 ? RECORD_ID.test(x) && !PAGE_NAME.test(x) : !x.includes('/'));
  return page && partsOf(page.path).every((x, i) => isArg(x) || x === at[i]) && at.every(clean) ? { page, args: at.filter((_, i) => isArg(partsOf(page.path)[i]!)) } : undefined;
};
export const pageOf = (address: string): Page | undefined => lineOf(address)?.page;

const whoIs = (plan: AccessPlan, roleIds: ReadonlyArray<string>): Who => ({
  plan, ids: roleIds, held: plan.roles.filter((r) => roleIds.includes(r.id)), strange: roleIds.some((id) => !plan.roles.some((r) => r.id === id)),
});

const planOf = (known: KnownPlan): AccessPlan | null => (known === 'first_owner' ? null : known);

/** May these roles open this address? Without a readable plan only the start page opens, and an address outside the table never does. */
export function mayOpen(plan: KnownPlan, roleIds: ReadonlyArray<string>, address: string): boolean {
  const line = lineOf(address);
  if (!line) return false;
  if (plan === 'first_owner') return line.page.beforePlan === true;
  if (!plan) return line.page.path === '/home/';
  return line.page.opens(whoIs(plan, roleIds), line.args);
}

/** `id`: a word of `shell.nav`, or a record type with its own `label`. `under`: the addresses that mark the entry as the current one. */
export type MenuItem = { id: string; href: string; under: string; label?: string };
export type MenuSection = { id: 'workspace' | 'records'; items: ReadonlyArray<MenuItem> };

export function menuFor(plan: KnownPlan, roleIds: ReadonlyArray<string>, locale: string): MenuSection[] {
  const items: MenuItem[] = [];
  const inUse = planOf(plan);
  for (const page of PAGES) {
    if (!page.menu || items.some((i) => i.id === page.menu) || page.offered?.(plan) === false) continue;
    const href = (page.addresses ?? [page.path]).find((a) => mayOpen(plan, roleIds, a));
    if (href) items.push({ id: page.menu, href, under: PAGES.find((p) => p.menu === page.menu)!.path.replace(/:.*$/, '') });
  }
  const records = (inUse?.entities ?? [])
    .map((e) => ({ id: e.id, href: `/records/${e.id}/`, under: `/records/${e.id}/`, label: pick(e.pluralLabels, locale, e.id) }))
    .filter((i) => mayOpen(plan, roleIds, i.href));
  return [{ id: 'workspace', items }, ...(records.length ? [{ id: 'records' as const, items: records }] : [])];
}

/**
 * The kinds of notice these roles get from the sample feed, by the pages they open. With the real feed the server decides
 * (services/operate/agui/rights.py). Nobody gets one without a role that the plan has.
 */
export function sampleNotices(plan: KnownPlan, roleIds: ReadonlyArray<string>): Array<'agents' | 'board' | 'inbox' | 'hr'> {
  const inUse = planOf(plan);
  if (!inUse || !mayOpen(inUse, roleIds, '/chat/')) return [];
  const open: Array<'agents' | 'board' | 'inbox' | 'hr'> = ['agents'];
  if (mayOpen(plan, roleIds, '/projects/')) open.push('board');
  if (mayOpen(plan, roleIds, '/inbox/')) open.push('inbox');
  if (whoIs(inUse, roleIds).held.some(givesAccess)) open.push('hr'); // it has no page yet
  return open;
}

const OVERVIEW = ['owner_overview', 'worklist_and_kpis'];
/**
 * The parts of the start page, each with the roles the server gives the company's figures to and every record type the part
 * holds. The server gives the first two; for the others it has nothing yet, and they follow the same rule.
 */
const COMPANY = METRICS['sales.revenue']!.roles;
const HOME: Readonly<Record<HomePart, Given>> = {
  sales_month: METRICS['sales.revenue']!,
  receivables: METRICS['finance.receivables_outstanding']!,
  cash: { roles: COMPANY, records: ['payment'] },
  awaiting_approval: { roles: COMPANY, records: WAITING_RECORDS },
  // Deliveries scheduled are to be counted from the sales orders that are due. A source that counts delivery notes has to add that type here.
  today: { roles: COMPANY, records: ['sales_order', 'sales_invoice', 'purchase_invoice', 'payment'] },
  invoice_paid: { roles: COMPANY, records: ['sales_invoice', 'payment'] },
  approved: { roles: COMPANY, records: WAITING_RECORDS },
  drafted: { roles: COMPANY, records: WAITING_RECORDS },
  // The event names an item and no quantity or warehouse. A source that sends one of these has to add the record type it comes from.
  stock_low: { roles: COMPANY, records: ['item'] },
  order_created: { roles: COMPANY, records: ['sales_order'] },
};
/** Which parts of the overview these roles see. None without a role whose plan asks for the overview, and none by a role's name or function: the right to read has to be there. */
export const homeParts = (plan: KnownPlan, roleIds: ReadonlyArray<string>): HomePart[] => {
  const known = planOf(plan);
  const who = known && whoIs(known, roleIds);
  if (!who || !who.held.some((r) => OVERVIEW.includes(r.homeView?.layout ?? ''))) return [];
  return (Object.keys(HOME) as HomePart[]).filter((p) => given(who, HOME[p]));
};
/** The start page is the overview for whoever sees a part of it, and the list of open pages for everybody else. */
export const opensOverview = (plan: KnownPlan, roleIds: ReadonlyArray<string>): boolean => homeParts(plan, roleIds).length > 0;

/** Is this report open to these roles? For the sample port, which stands in for the server. */
export const opensReport = (plan: KnownPlan, roleIds: ReadonlyArray<string>, r: AccessPlan['reports'][number]): boolean => {
  const known = planOf(plan);
  return known !== null && report(whoIs(known, roleIds), r);
};

const SERVED = new Set(Object.values(METRICS).map((m) => m.department));
/**
 * Is this closed page one that no role opens, so that there is nobody to ask? Everybody is told of a department without figures on
 * the server: that is so in every company. Of any other address only whoever can give access is told, since the answer says
 * something about the plan (a module that is off).
 */
export const closedToAll = (plan: KnownPlan, roleIds: ReadonlyArray<string>, address: string): boolean => {
  const known = planOf(plan);
  if (!known) return false;
  const line = lineOf(address);
  if (line?.page.path === '/departments/:id/' && !SERVED.has(line.args[0]!)) return true;
  return whoIs(known, roleIds).held.some(givesAccess) && !known.roles.some((r) => mayOpen(known, [r.id], address));
};

/** The names of the roles whose people can give access. */
export const accessGivers = (plan: KnownPlan, locale: string): string[] => (planOf(plan)?.roles ?? []).filter(givesAccess).map((r) => pick(r.labels, locale, r.id));

/** Why asking for access will not help yet: every role this person holds is limited in a way that is not built (SEC-024). */
export const waitsForLimit = (plan: KnownPlan, roleIds: ReadonlyArray<string>): boolean => {
  const known = planOf(plan);
  const held = known ? whoIs(known, roleIds).held : [];
  return held.length > 0 && !held.some(applied);
};

/** The views of a module that name one of these roles, by id; a role that the plan does not have counts for nothing. Whether the module's page opens is `mayOpen`. */
export const viewsOf = (plan: KnownPlan, roleIds: ReadonlyArray<string>, key: string): string[] => {
  const known = planOf(plan);
  if (!known || !Object.hasOwn(known.modules, key)) return [];
  const { held } = whoIs(known, roleIds);
  return (known.modules[key]!.views ?? []).filter((v) => held.some((r) => v.visibleToRoles.includes(r.id))).map((v) => v.id);
};

const PAGE_OF: ReadonlyMap<string, string> = new Map([['list', ''], ['create', 'new/'], ['export', 'export/']]);
/** The tools of record types whose page is open, so that no list or form links to a page that is closed. */
export const openTools = <T extends { name: string; entity: string | null }>(plan: KnownPlan, roleIds: ReadonlyArray<string>, tools: ReadonlyArray<T>): T[] =>
  tools.filter((t) => t.entity === null || mayOpen(plan, roleIds, `/records/${t.entity}/${PAGE_OF.get(t.name.slice(t.entity.length + 1)) ?? 'one/'}`));
