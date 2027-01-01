// WEB-011: the part of a company's applied plan that says who may open what. It comes in through SessionProvider only, and
// always through `readPlan`: a plan with one part that cannot be read counts as no plan at all, so nothing opens by mistake.
import type { Loc } from '../blueprint/types';

export type PlanRole = {
  id: string;
  labels: Loc;
  function: string;
  scope: { type: string; values?: ReadonlyArray<string> };
  isAdmin?: boolean;
  /** May the chat act for this role? Yes, unless the plan says no (contracts/blueprint.schema.json). */
  canUseChatActions?: boolean;
  permissions: ReadonlyArray<{ entity: string; actions: ReadonlyArray<string>; hiddenFields?: ReadonlyArray<string> }>;
  homeView?: { layout: string };
};
export type PlanTool = { name: string; entity: string | null; requires: { roles: ReadonlyArray<string> } };
/** A module is on when its key is there. `roles` grants nothing: a role also needs `read` on the record type (contracts/blueprint-modules.md). */
export type PlanModule = {
  entities: Readonly<Record<string, string>>;
  roles: Readonly<Partial<Record<'manage' | 'work' | 'view', ReadonlyArray<string>>>>;
  views?: ReadonlyArray<{ id: string; concept: string; visibleToRoles: ReadonlyArray<string> }>;
};
export type AccessPlan = {
  roles: ReadonlyArray<PlanRole>;
  /** With their fields and rows: a hidden field closes every figure and the export (access/pages.ts, `hides`). */
  entities: ReadonlyArray<{
    id: string; kind: string; pluralLabels: Loc;
    fields: ReadonlyArray<{ id: string; visibleToRoles?: ReadonlyArray<string> }>;
    relations?: ReadonlyArray<{ kind?: string; target: string }>;
  }>;
  tools: ReadonlyArray<PlanTool>;
  modules: Readonly<Record<string, PlanModule>>;
  reports: ReadonlyArray<{ visibleToRoles: ReadonlyArray<string>; metrics: ReadonlyArray<{ ref: string }> }>;
};

/**
 * What is known about the plan. `first_owner`: the company has no applied plan yet, and the server says that this person is
 * the one recorded at sign-up (ADR-0087 `bootstrap_owner`, ADR-0159). Null: nothing that opens more than the start page.
 */
export type KnownPlan = AccessPlan | 'first_owner' | null;
/** `none`: the company has no applied plan yet. */
export type PlanAnswer = { status: 'ready'; plan: AccessPlan } | { status: 'none'; plan: 'first_owner' | null } | { status: 'failed'; plan: null };

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v);
const isText = (v: unknown): v is string => typeof v === 'string' && v !== '';
const isTexts = (v: unknown): boolean => Array.isArray(v) && v.every(isText);
const isWords = (v: unknown): boolean => isObj(v) && Object.values(v).every((x) => typeof x === 'string');
const list = (v: unknown, ok: (x: Obj) => boolean): boolean => Array.isArray(v) && v.every((x) => isObj(x) && ok(x));
const optional = (v: unknown, ok: (x: unknown) => boolean): boolean => v === undefined || ok(v);

const isRole = (r: Obj) =>
  isText(r.id) && isText(r.function) && isWords(r.labels) &&
  isObj(r.scope) && isText(r.scope.type) && optional(r.scope.values, isTexts) &&
  optional(r.isAdmin, (v) => typeof v === 'boolean') && optional(r.canUseChatActions, (v) => typeof v === 'boolean') &&
  list(r.permissions, (p) => isText(p.entity) && isTexts(p.actions) && optional(p.hiddenFields, isTexts)) &&
  optional(r.homeView, (v) => isObj(v) && isText(v.layout));
const isEntity = (e: Obj) =>
  isText(e.id) && isText(e.kind) && isWords(e.pluralLabels) &&
  list(e.fields, (f) => isText(f.id) && optional(f.visibleToRoles, isTexts)) &&
  optional(e.relations, (v) => list(v, (x) => isText(x.target) && optional(x.kind, isText)));
const isModule = (m: unknown) =>
  isObj(m) && isObj(m.entities) && Object.values(m.entities).every(isText) &&
  isObj(m.roles) && Object.values(m.roles).every(isTexts) &&
  optional(m.views, (v) => list(v, (x) => isText(x.id) && isText(x.concept) && isTexts(x.visibleToRoles)));
const once = (v: unknown, key: string) => new Set((v as Obj[]).map((x) => x[key])).size === (v as Obj[]).length;

/** The plan, or null when any part of it is missing, has another shape or names a role, a record type or a tool twice. */
export function readPlan(raw: unknown): AccessPlan | null {
  const ok =
    isObj(raw) &&
    list(raw.roles, isRole) && once(raw.roles, 'id') &&
    list(raw.entities, isEntity) && once(raw.entities, 'id') &&
    list(raw.tools, (t) => isText(t.name) && (t.entity === null || isText(t.entity)) && isObj(t.requires) && isTexts(t.requires.roles)) && once(raw.tools, 'name') &&
    isObj(raw.modules) && Object.values(raw.modules).every(isModule) &&
    list(raw.reports, (r) => isTexts(r.visibleToRoles) && list(r.metrics, (m) => isText(m.ref)) && (r.metrics as unknown[]).length > 0);
  return ok ? (raw as unknown as AccessPlan) : null;
}

/** The answer to "what is this company's plan?": the plan, or exactly `{ applied: false, firstOwner: true | false }`. Anything else, and a mix of both, has failed. */
export function readAnswer(raw: unknown): PlanAnswer {
  if (isObj(raw) && 'applied' in raw) {
    if (raw.applied !== false || typeof raw.firstOwner !== 'boolean' || Object.keys(raw).length !== 2) return { status: 'failed', plan: null };
    return { status: 'none', plan: raw.firstOwner ? 'first_owner' : null };
  }
  const plan = readPlan(raw);
  return plan ? { status: 'ready', plan } : { status: 'failed', plan: null };
}
