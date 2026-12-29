import type { SessionClaims } from '../lib/session';
import { liveHome, simulatingHome } from './fixture';
import { practiceOn, readFigures } from './practice';
import { cashOf, overdueOf, owedOf } from './practiceParts';
import type { HomeOverview } from './types';

/**
 * The only way the home screen reads anything. REAL WIRING GOES HERE (a later row): the gateway returns the overview for
 * the caller's token, and the SERVER scopes it to the caller's roles. The fixture copies that rule: deny by default, and
 * only the owner and the accountant see money and approvals.
 */
/** `signal` stops the reading when the page is left. */
export type HomePort = { overview: (claims: SessionClaims, signal?: AbortSignal) => Promise<HomeOverview | null> };

export const FINANCE_ROLES = ['owner', 'accountant'];

export const scopeOverview = (o: HomeOverview, roles: ReadonlyArray<string>): HomeOverview =>
  roles.some((r) => FINANCE_ROLES.includes(r)) ? o : { ...o, today: null, kpis: [], cash: undefined, approvals: [], activity: [] };

/** WEB-062: home of the judge's practice company. No time of day and no past months exist, so no today, activity or trend. */
export async function practiceOverview(signal?: AbortSignal): Promise<HomeOverview> {
  const base: HomeOverview = { asOf: '', buildState: 'practice', simulated: true, today: null, kpis: [], approvals: [], activity: [] };
  const answer = await readFigures(signal);
  if (answer.kind !== 'ready') {
    return { ...base, practice: answer.kind === 'refused' ? { state: 'refused', message: answer.message, again: answer.again } : { state: answer.kind } };
  }
  const { data } = answer;
  return {
    ...base,
    asOf: data.home.asOf,
    kpis: data.home.kpis.map((k) => ({ ...k, overdue: overdueOf(k.overdue), after: owedOf(k.after) })),
    cash: cashOf(data.home.cash),
    approvals: data.home.approvals,
    practice: { state: 'ready', period: data.period.period, vat: data.vatRegistered, waiting: data.waiting },
  };
}

export const fixtureHomePort: HomePort = {
  overview: async (claims, signal) => {
    if (practiceOn('/home/')) return scopeOverview(await practiceOverview(signal), claims.roles);
    const o = claims.tenantId === 'tenant-fixture-a' ? liveHome : claims.tenantId === 'tenant-fixture-b' ? simulatingHome : null;
    return o ? scopeOverview(o, claims.roles) : null;
  },
};
