import type { SessionClaims } from '../lib/session';
import { liveHome, simulatingHome } from './fixture';
import { practiceOpen, type HomePart } from './parts';
import { practiceOn, readFigures } from './practice';
import { cashOf, overdueOf, owedOf } from './practiceParts';
import type { HomeOverview } from './types';

/**
 * The only way the home screen reads anything. REAL WIRING GOES HERE (a later row): the gateway returns the overview for
 * the caller's token, and the SERVER scopes it to the caller's roles. Who gets the overview is asked before this port is
 * (`homeParts`, access/pages.ts), and the page shows only the parts that person may read (`shownTo`, parts.ts).
 */
/** `signal` stops the reading when the page is left; `open` are the parts this person may read, none unless it is said. */
export type HomePort = { overview: (claims: SessionClaims, signal?: AbortSignal, open?: ReadonlyArray<HomePart>) => Promise<HomeOverview | null> };

/** WEB-062: home of the judge's practice company. No time of day and no past months exist, so no today, activity or trend. */
export async function practiceOverview(signal?: AbortSignal, open: ReadonlyArray<HomePart> = []): Promise<HomeOverview> {
  const base: HomeOverview = { asOf: '', buildState: 'practice', simulated: true, today: null, kpis: [], approvals: [], activity: [] };
  if (!practiceOpen(open)) return base;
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
  overview: async (claims, signal, open) => {
    if (practiceOn('/home/')) return practiceOverview(signal, open);
    return claims.tenantId === 'tenant-fixture-a' ? liveHome : claims.tenantId === 'tenant-fixture-b' ? simulatingHome : null;
  },
};
