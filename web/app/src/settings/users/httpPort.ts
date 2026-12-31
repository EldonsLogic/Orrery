// WEB-010, ADR-0159: the people of the workspace from our own route. Contract: contracts/member-routes.json. The browser
// sends its session cookie and nothing else; the server decides from the verified token who may see what. The answer is
// checked whole: one bad part refuses all, because a list with a person missing would not be true.
import type { Loc } from '../../blueprint/types';
import { isMatch, isObject, isOneOf, isText, listOf, requestJson, type HttpOptions } from '../../lib/liveData';

/** Off unless the build sets NEXT_PUBLIC_MEMBERS_LIVE=1. No gateway serves the route yet, so with it the screen shows a plain error. */
export const membersLive = () => process.env.NEXT_PUBLIC_MEMBERS_LIVE === '1';

const PATH = '/v1/members';
export const REFUSALS = ['denied', 'MBR-001', 'MBR-002'];
/** The contract's `limits`. A text is counted in characters, not in UTF-16 units. */
export const LIMITS = { members: 1000, invites: 1000, roles: 200, name: 200, address: 320, rolesPerMember: 1000, placesPerRole: 1000 };
// contracts/blueprint.schema.json: the departments and scopes a role can have. The screen has a word for each.
export const FUNCTIONS = ['owner', 'general_manager', 'finance', 'accounting', 'sales', 'purchasing', 'warehouse', 'hr', 'operations', 'support', 'read_only', 'custom'] as const;
export const SCOPES = ['company', 'branch', 'warehouse', 'department', 'own_records', 'assigned_records'] as const;

/** `ref` names a person inside one answer only. `closed`: their account is switched off, so they cannot sign in. */
export type LiveMember = { ref: string; name: string | null; roleIds: ReadonlyArray<string>; status: 'active' | 'suspended' | 'closed'; self: boolean };
/** `invitedBy` is a `ref`, or null when that person is not in this answer. `expiresAt` is in seconds since 1970. */
export type LiveInvite = { kind: 'email' | 'phone'; address: string | null; expiresAt: number; invitedBy: string | null };
export type LiveRole = { id: string; labels: Loc; function: (typeof FUNCTIONS)[number]; scope: { type: (typeof SCOPES)[number]; places: ReadonlyArray<Loc> }; isAdmin: boolean };
export type MembersAnswer =
  | { ok: true; members: ReadonlyArray<LiveMember>; invites: ReadonlyArray<LiveInvite>; roles: ReadonlyArray<LiveRole> }
  | { ok: false; code: string };
export interface MembersPort {
  read(): Promise<MembersAnswer>;
}

const REF = /^m[1-9]\d{0,3}$/;
const ROLE = /^[a-z][a-z0-9_]{1,63}$/;
const isShown = (v: unknown, max: number) => v === null || (isText(v, 2 * max) && v !== '' && [...v].length <= max);
const isLoc = (v: unknown): v is Loc => isObject(v) && [v.en, v.ar].every((x) => x !== null && isShown(x, LIMITS.name));
const isMember = (v: unknown): v is LiveMember =>
  isObject(v) && isMatch(v.ref, REF) && isShown(v.name, LIMITS.name) && listOf(v.roleIds, (r): r is string => isMatch(r, ROLE), LIMITS.rolesPerMember) &&
  isOneOf(v.status, ['active', 'suspended', 'closed'] as const) && typeof v.self === 'boolean';
const isInvite = (v: unknown): v is LiveInvite =>
  isObject(v) && isOneOf(v.kind, ['email', 'phone'] as const) && isShown(v.address, LIMITS.address) &&
  Number.isSafeInteger(v.expiresAt) && (v.expiresAt as number) > 0 && (v.expiresAt as number) < 1e11 && (v.invitedBy === null || isMatch(v.invitedBy, REF));
const isRole = (v: unknown): v is LiveRole =>
  isObject(v) && isMatch(v.id, ROLE) && isLoc(v.labels) && isOneOf(v.function, FUNCTIONS) && typeof v.isAdmin === 'boolean' &&
  isObject(v.scope) && isOneOf(v.scope.type, SCOPES) && listOf(v.scope.places, isLoc, LIMITS.placesPerRole);
const differ = (ids: ReadonlyArray<string>) => new Set(ids).size === ids.length;

function answerOf(v: unknown): MembersAnswer | null {
  if (!isObject(v) || v.canChangeRoles !== false) return null; // this screen has no way to change a role
  const { members, invites, roles } = v;
  if (!listOf(members, isMember, LIMITS.members) || !listOf(invites, isInvite, LIMITS.invites) || !listOf(roles, isRole, LIMITS.roles)) return null;
  const refs = members.map((m) => m.ref);
  const whole = differ(refs) && members.filter((m) => m.self).length === 1 && roles.length > 0 && differ(roles.map((r) => r.id)) &&
    invites.every((i) => i.invitedBy === null || refs.includes(i.invitedBy));
  return whole ? { ok: true, members, invites, roles } : null;
}

export function createHttpMembersPort(opts: HttpOptions = {}): MembersPort {
  return {
    async read() {
      const a = await requestJson(PATH, opts, REFUSALS);
      return a.ok ? (answerOf(a.body) ?? { ok: false, code: 'other' }) : { ok: false, code: a.code };
    },
  };
}
export const httpMembers = createHttpMembersPort();
