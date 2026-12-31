// WEB-011: the one table of the app's pages: which roles open each, where it stands in the menu, and which server check
// guards what it shows. The menu, the start page and the guard on every address (PageGate) read it, nothing else decides.
//
// It protects nothing. The pages are files that anybody can fetch, and they carry no company's data. What counts is the
// server's own check at every request, named in `check`; null means that no server route exists yet and the page shows
// samples only. No check named here is reached by a deployed web app today: there is no real session yet.
//
// The rules copy the server's, so that the menu offers nothing the server would refuse:
// - a role the plan does not have gives nothing, and there is no default role (ADR-0039 item 7);
// - a role limited to a branch, a warehouse, a department or assigned records gives nothing until the limit is built
//   (ADR-0039 item 4; SEC-024);
// - roles with different scopes on one record type give nothing on it (ADR-0153);
// - a figure covers the whole company, so only a role for the whole company opens it (ADR-0126 item 17).
//
// Before a company has an applied plan there are no roles. Then only the first owner, recorded at sign-up, opens the pages
// marked `beforePlan` (Eldon's answer of 2026-12-31, ADR-0159). The server states that fact; a role called "owner" is not it.
import { pick } from '../records/labels';
import { liveServices } from '../lib/live';
import { membersLive } from '../settings/users/httpPort';
import type { AccessPlan, KnownPlan, PlanRole } from './plan';

/** `held`: the caller's roles that the plan has. `strange`: the caller also holds one that it does not have. */
type Who = { plan: AccessPlan; held: ReadonlyArray<PlanRole>; strange: boolean };
/** `rest`: the parts of the address after the page's own path. */
type Rule = (who: Who, rest: ReadonlyArray<string>) => boolean;

const whole = (r: PlanRole) => r.scope.type === 'company';
const applied = (r: PlanRole) => whole(r) || r.scope.type === 'own_records';
const scopeKey = (r: PlanRole) => JSON.stringify([r.scope.type, [...(r.scope.values ?? [])].sort()]);
/** Their rights can be used together: one scope for all of them, and one that is applied today. */
const usable = (roles: ReadonlyArray<PlanRole>) => roles.length > 0 && roles.every(applied) && new Set(roles.map(scopeKey)).size === 1;

const anyRole: Rule = ({ held }) => held.length > 0;
const owner: Rule = ({ held }) => held.some((r) => r.function === 'owner' && whole(r));
/** Branding and document templates: `isAdmin` alone, as the contract and doctemplates/core.py say. */
const admin: Rule = ({ held }) => held.some((r) => r.isAdmin === true);
const givesAccess = (r: PlanRole) => whole(r) && (r.isAdmin === true || r.function === 'owner');
/** ADR-0159 items 2 and 8: on the real port everybody signed in may ask, and the server decides. */
const people: Rule = ({ held }) => membersLive() || held.some(givesAccess);

const figures = ({ held, strange }: Who, readers: ReadonlyArray<string>) => {
  const mine = held.filter((r) => readers.includes(r.id));
  return !strange && mine.length > 0 && mine.every(whole);
};
const department: Rule = (who, [id]) => who.plan.departments.some((d) => d.id === id && figures(who, d.visibleToRoles));
const reports: Rule = (who) => who.plan.reports.some((r) => figures(who, r.visibleToRoles));

/** By the generated tools of the plan, as toolapi/authorize.py: a role that may not read a record type gives none of its tools. */
const record: Rule = ({ plan, held }, [entity, page]) => {
  if (!plan.entities.some((e) => e.id === entity && e.kind !== 'child')) return false;
  const verb = page === undefined || page === 'export' ? 'list' : page === 'new' || page === 'import' ? 'create' : 'get';
  const rolesOf = (v: string) => plan.tools.find((t) => t.name === `${entity}.${v}` && t.entity === entity)?.requires.roles ?? [];
  const mine = held.filter((r) => rolesOf(verb).includes(r.id) && rolesOf('get').includes(r.id));
  // Whoever may read items reads all of them (`SHARED` in toolapi/made_of.py), so their scopes need not be the same.
  return entity === 'item' && verb !== 'create' ? mine.some(applied) : usable(mine);
};

/** The module is on, one of the caller's roles is in its list (or in that of a view) and may read the record type. */
const inModule = (key: string, concept: string): Rule => ({ plan, held }) => {
  const m = Object.hasOwn(plan.modules, key) ? plan.modules[key]! : undefined;
  const entity = m && Object.hasOwn(m.entities, concept) ? m.entities[concept] : undefined;
  if (!m || !entity) return false;
  const listed = m.views ? m.views.filter((v) => v.concept === concept).flatMap((v) => v.visibleToRoles) : Object.values(m.roles).flat();
  const readers = held.filter((r) => r.permissions.some((p) => p.entity === entity && p.actions.includes('read')));
  return usable(readers) && readers.some((r) => listed.includes(r.id));
};

export type Page = {
  /** The start of an address in whole parts; the closest one counts. */
  path: string;
  opens: Rule;
  /** The file that checks the caller on the server, or null. */
  check: string | null;
  /** The menu entry it belongs to: a word of `shell.nav`. An entry leads to its first page that is open. */
  menu?: string;
  /** Where the entry may lead when the path itself is no page. */
  addresses?: (plan: AccessPlan) => ReadonlyArray<string>;
  /** The entry shows only while this is true; the address is not affected. */
  offered?: (plan: KnownPlan) => boolean;
  /** Open for the first owner while the company has no applied plan. */
  beforePlan?: true;
};

const FIGURES = 'services/operate/readroutes/core.py'; // switched off until OPR-047
const RECORDS = 'services/operate/toolapi/authorize.py';

/** In the order of the menu. The start page is the least that anybody signed in sees. */
export const PAGES: ReadonlyArray<Page> = [
  { path: '/home/', opens: () => true, check: null, menu: 'home', beforePlan: true },
  { path: '/onboarding/', opens: owner, check: null, menu: 'onboarding', offered: (p) => p === 'first_owner', beforePlan: true }, // a guide without company data
  // The chat's check is on the person and the company; each tool it calls has its own check.
  { path: '/chat/', opens: anyRole, check: 'services/operate/agui/core.py', menu: 'chat', beforePlan: true },
  { path: '/departments/', opens: department, check: FIGURES, menu: 'departments', addresses: (p) => p.departments.map((d) => `/departments/${d.id}/`) },
  { path: '/reports/', opens: reports, check: FIGURES, menu: 'reports' },
  { path: '/crm/', opens: inModule('crm', 'opportunity'), check: null, menu: 'crm' },
  { path: '/crm/leads/', opens: inModule('crm', 'lead'), check: null, menu: 'crm' },
  { path: '/inbox/', opens: inModule('inbox', 'conversation'), check: null, menu: 'inbox' },
  { path: '/marketing/', opens: inModule('marketing', 'campaign'), check: null, menu: 'marketing' },
  { path: '/marketing/email/', opens: inModule('marketing', 'email_campaign'), check: null, menu: 'marketing' },
  { path: '/projects/', opens: inModule('projects', 'task'), check: null, menu: 'projects' },
  { path: '/manufacturing/', opens: inModule('manufacturing', 'work_order'), check: null, menu: 'manufacturing' },
  { path: '/manufacturing/boms/', opens: inModule('manufacturing', 'bom'), check: null, menu: 'manufacturing' },
  { path: '/payroll/', opens: inModule('payroll', 'payroll_run'), check: null, menu: 'payroll' },
  { path: '/blueprint/', opens: anyRole, check: null, menu: 'blueprint', beforePlan: true },
  // The decision reaches a server only against the local demo host (WEB-062), so only then does the menu offer it.
  { path: '/approval/', opens: owner, check: 'services/discovery/owner_approval/flow.py', menu: 'approval', offered: () => liveServices() !== null, beforePlan: true },
  { path: '/settings/users/', opens: people, check: 'services/control-plane/members/routes.py', menu: 'users' }, // no gateway serves it yet
  { path: '/settings/branding/', opens: admin, check: null, menu: 'branding' },
  { path: '/settings/documents/', opens: admin, check: 'services/operate/doctemplates/core.py', menu: 'documents' },
  { path: '/records/', opens: record, check: RECORDS },
  // Pages of the online judge demo alone (WEB-062): in every other build they answer "not found" themselves.
  ...['accountant', 'approvals', 'ask', 'connections', 'documents', 'files', 'memory', 'notifications', 'practice', 'reminders', 'search', 'tools']
    .map((id): Page => ({ path: `/${id}/`, opens: () => true, check: null })),
];

const partsOf = (address: string) => address.split('/').filter(Boolean);
const startsWith = (at: ReadonlyArray<string>, path: ReadonlyArray<string>) => path.every((p, i) => at[i] === p);

export const pageOf = (address: string): Page | undefined => {
  const at = partsOf(address);
  return PAGES.filter((p) => startsWith(at, partsOf(p.path))).sort((a, b) => partsOf(b.path).length - partsOf(a.path).length)[0];
};

const whoIs = (plan: AccessPlan, roleIds: ReadonlyArray<string>): Who => ({
  plan, held: plan.roles.filter((r) => roleIds.includes(r.id)), strange: roleIds.some((id) => !plan.roles.some((r) => r.id === id)),
});

const planOf = (known: KnownPlan): AccessPlan | null => (known === 'first_owner' ? null : known);

/** May these roles open this address? Without a readable plan only the start page opens, and an address outside the table never does. */
export function mayOpen(plan: KnownPlan, roleIds: ReadonlyArray<string>, address: string): boolean {
  const page = pageOf(address);
  if (!page) return false;
  if (plan === 'first_owner') return page.beforePlan === true;
  if (!plan) return page.path === '/home/';
  return page.opens(whoIs(plan, roleIds), partsOf(address).slice(partsOf(page.path).length));
}

/** `id`: a word of `shell.nav`, or a record type with its own `label`. `under`: the addresses that mark the entry as the current one. */
export type MenuItem = { id: string; href: string; under: string; label?: string };
export type MenuSection = { id: 'workspace' | 'records'; items: ReadonlyArray<MenuItem> };

export function menuFor(plan: KnownPlan, roleIds: ReadonlyArray<string>, locale: string): MenuSection[] {
  const items: MenuItem[] = [];
  const inUse = planOf(plan);
  for (const page of PAGES) {
    if (!page.menu || items.some((i) => i.id === page.menu) || page.offered?.(plan) === false) continue;
    const href = (inUse && page.addresses ? page.addresses(inUse) : [page.path]).find((a) => mayOpen(plan, roleIds, a));
    if (href) items.push({ id: page.menu, href, under: PAGES.find((p) => p.menu === page.menu)!.path });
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
/** Does the plan give one of these roles the start page with the company's figures? They cover the whole company, so the role has to as well. */
export const opensOverview = (plan: KnownPlan, roleIds: ReadonlyArray<string>): boolean =>
  plan !== null && plan !== 'first_owner' && whoIs(plan, roleIds).held.some((r) => whole(r) && OVERVIEW.includes(r.homeView?.layout ?? ''));

/** The names of the roles whose people can give access. */
export const accessGivers = (plan: KnownPlan, locale: string): string[] => (planOf(plan)?.roles ?? []).filter(givesAccess).map((r) => pick(r.labels, locale, r.id));

/** Why asking for access will not help yet: every role this person holds is limited in a way that is not built (SEC-024). */
export const waitsForLimit = (plan: KnownPlan, roleIds: ReadonlyArray<string>): boolean => {
  const known = planOf(plan);
  const held = known ? whoIs(known, roleIds).held : [];
  return held.length > 0 && !held.some(applied);
};
