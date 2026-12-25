import { can } from './access';
import type { AuditEntry, GrantRecord } from './types';

export type AuditFilter = { tenant?: string; actor?: string; action?: string };

/**
 * Who did it. The entry of a granted access names the staff member who got it; who gave it stands in the grant. Without that
 * grant nobody is named.
 */
export const actorOf = (e: AuditEntry, grants: ReadonlyArray<GrantRecord>): string | null =>
  e.action === 'support.granted' ? (grants.find((g) => g.grantId === e.detail)?.approvedBy ?? null) : e.subject;

/**
 * Newest first. `audit.view.all` sees everything; `audit.view.own` only entries whose subject is the
 * viewer; no permission sees nothing. Filters are exact matches (an empty filter matches all).
 */
export function buildAuditView(
  entries: ReadonlyArray<AuditEntry>,
  roles: ReadonlyArray<unknown>,
  staffId: string,
  filter: AuditFilter = {},
  grants: ReadonlyArray<GrantRecord> = [],
): AuditEntry[] {
  const all = can(roles, 'audit.view.all');
  if (!all && !can(roles, 'audit.view.own')) return [];
  return entries
    .filter((e) => all || e.subject === staffId)
    .filter((e) => !filter.tenant || e.tenant === filter.tenant)
    .filter((e) => !filter.actor || actorOf(e, grants) === filter.actor)
    .filter((e) => !filter.action || e.action === filter.action)
    .slice()
    .sort((a, b) => b.at - a.at || b.seq - a.seq);
}

export const distinct = (vals: ReadonlyArray<string | null>): string[] =>
  [...new Set(vals.filter((v): v is string => !!v))].sort();
