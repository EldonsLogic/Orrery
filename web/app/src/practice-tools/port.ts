// Three pages worked out from the judge's own approved plan (WEB-062, slice E2): `GET /v1/demo/tools`, `GET /v1/demo/accountant` and
// `POST /v1/demo/search`, same origin, proved by the session cookie. The answers are what tool_rows(), accountant_rows() and find() in
// services/studio/practice return. Each is drawn only when it has the whole shape the page reads and says that it is a stand-in.
import { ask, readCompany, type Refusal, type Text } from '../demo/company';
import { isMatch, isObject, isOneOf, isText, listOf } from '../lib/liveData';

export type Loaded<T> = { kind: 'ready'; data: T } | Refusal;
export const LEVELS = [0, 1, 2, 3, 4] as const;
const ASSISTANT = ['reads', 'does', 'asks', 'never'] as const;
const KINDS = ['customer', 'supplier', 'item'] as const;
const ROLES = ['owner', 'accountant', 'purchasing'] as const; // ROLES in find.py
export type RoleWord = (typeof ROLES)[number];
export const MOST = 20; // MOST in find.py: the search stops there

/** Roles are positions in `roles`; `conditional`: the approvers decide only when one of the plan's rules applies. */
export type Action = {
  label: Text;
  level: (typeof LEVELS)[number];
  assistant: (typeof ASSISTANT)[number];
  conditional: boolean;
  /** A yes the plan asks for and the assistant's own check does not ask for yet. */
  notAsked: boolean;
  roles: number[];
  approvers: number[];
  moves: Array<{ label: Text; person: boolean }>;
};
export type ToolRows = { company: Text; roles: Text[]; total: number; assistant: number; levels: number[]; types: Array<{ label: Text; actions: Action[] }> };
export type Hit = { kind: (typeof KINDS)[number]; type: Text; id: string; name: Text; matched: Text[] };
export type Found = { role: RoleWord; roles: Array<{ role: RoleWord; label: Text }>; sees: Text[]; hits: Hit[] };
export type Rule = { label: Text; applies: Text; when: Text[]; steps: Array<{ role: Text; mode: Text; hours: number | null; then: Text | null }> };
export type Section = { title: Text; text: Text | null; rows: Array<{ label: Text; value: Text }>; rules: Rule[] };
export type AccountantRows = { company: Text; sections: Section[] };

const isLocal = (v: unknown): v is Text => isObject(v) && isText(v.en, 600) && isText(v.ar, 600);
const isCount = (v: unknown): v is number => Number.isSafeInteger(v) && (v as number) >= 0;
/** An answer that does not say of itself that it is made up is not drawn. */
const isStandIn = (v: Record<string, unknown>) => v.standIn === true && v.realSystemBuilt === false;

const isMove = (v: unknown): v is Action['moves'][number] => isObject(v) && isLocal(v.label) && typeof v.person === 'boolean';
const isAction = (v: unknown): v is Action =>
  isObject(v) && isLocal(v.label) && LEVELS.some((n) => n === v.level) && isOneOf(v.assistant, ASSISTANT) && typeof v.conditional === 'boolean' && typeof v.notAsked === 'boolean' &&
  listOf(v.roles, isCount) && listOf(v.approvers, isCount) && listOf(v.moves, isMove);
const isType = (v: unknown): v is ToolRows['types'][number] => isObject(v) && isLocal(v.label) && listOf(v.actions, isAction);

/** The figures at the top are the service's own; the list below them must say the same. */
function isToolRows(v: unknown): v is ToolRows {
  if (!isObject(v) || !isStandIn(v) || !isLocal(v.company) || !listOf(v.roles, isLocal) || !listOf(v.levels, isCount) || !listOf(v.types, isType)) return false;
  const actions = v.types.flatMap((t) => t.actions);
  const { roles, levels } = v;
  return (
    v.total === actions.length && v.assistant === actions.filter((a) => a.assistant !== 'never').length &&
    levels.length === LEVELS.length && LEVELS.every((n) => levels[n] === actions.filter((a) => a.level === n).length) &&
    actions.every((a) => [...a.roles, ...a.approvers].every((i) => i < roles.length))
  );
}

const isHit = (v: unknown): v is Hit =>
  isObject(v) && isOneOf(v.kind, KINDS) && isLocal(v.type) && isMatch(v.id, /^[A-Za-z0-9][A-Za-z0-9_./-]{0,63}$/) && isLocal(v.name) && listOf(v.matched, isLocal);
const isRole = (v: unknown): v is Found['roles'][number] => isObject(v) && isOneOf(v.role, ROLES) && isLocal(v.label);
const isFound = (role: RoleWord) => (v: unknown): v is Found =>
  isObject(v) && isStandIn(v) && v.role === role && listOf(v.roles, isRole) && listOf(v.sees, isLocal) && listOf(v.hits, isHit, MOST);

const isStep = (v: unknown): v is Rule['steps'][number] =>
  isObject(v) && isLocal(v.role) && isLocal(v.mode) && (v.then === null ? v.hours === null : isLocal(v.then) && isCount(v.hours));
const isRule = (v: unknown): v is Rule => isObject(v) && isLocal(v.label) && isLocal(v.applies) && listOf(v.when, isLocal) && listOf(v.steps, isStep);
const isRow = (v: unknown): v is Section['rows'][number] => isObject(v) && isLocal(v.label) && isLocal(v.value);
const isSection = (v: unknown): v is Section =>
  isObject(v) && isLocal(v.title) && (v.text === null || isLocal(v.text)) && listOf(v.rows, isRow) && listOf(v.rules, isRule);
const isAccountantRows = (v: unknown): v is AccountantRows => isObject(v) && isStandIn(v) && isLocal(v.company) && listOf(v.sections, isSection);

export const readTools = (signal: AbortSignal): Promise<Loaded<ToolRows>> => readCompany<ToolRows>('tools', isToolRows, signal);
export const readAccountant = (signal: AbortSignal): Promise<Loaded<AccountantRows>> => readCompany<AccountantRows>('accountant', isAccountantRows, signal);
/** The words go in the body, so no address, history or server log holds them. */
export const search = (role: RoleWord, text: string, signal: AbortSignal): Promise<Loaded<Found>> =>
  ask('/v1/demo/search', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ role, text }), signal }, (body) => (isFound(role)(body) ? body : undefined));
