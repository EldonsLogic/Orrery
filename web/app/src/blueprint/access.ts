// How much of the plan a person reads; who opens the page is in access/pages.ts.
// Deny by default: only roles the Blueprint defines count. Owner and general manager see everything;
// every other role sees its own department: its roles, the records it may touch, its assistants.
import type { Blueprint, BpRole, Caller } from './types';

const SEE_ALL = new Set(['owner', 'general_manager']);

export type Scope = {
  all: boolean;
  roles: ReadonlyArray<BpRole>;
  entities: ReadonlySet<string>;
  locations: ReadonlySet<string>;
};

export function scopeOf(bp: Blueprint, caller: Caller): Scope {
  const roles = bp.roles.filter((r) => caller.roleIds.includes(r.id));
  const all = roles.some((r) => SEE_ALL.has(r.function));
  const entities = new Set(roles.flatMap((r) => (r.permissions ?? []).map((p) => p.entity)));
  const locations = new Set(roles.flatMap((r) => (['branch', 'warehouse', 'department'].includes(r.scope.type) ? (r.scope.values ?? []) : [])));
  return { all, roles, entities, locations };
}

/** Before a plan is applied nobody has a role yet: the first owner reads the draft as its owner (ADR-0159). */
export const readerOf = (bp: Blueprint, roleIds: ReadonlyArray<string>, firstOwner: boolean): Caller =>
  ({ roleIds: firstOwner ? bp.roles.filter((r) => r.function === 'owner').map((r) => r.id) : roleIds });
