// WEB-062: the lines under "What is not covered". The gap report (services/discovery/gap_analysis/analyse.py) asks for a
// report twice: once for the module that makes it (`reports.<id>`, from the plan's modules) and once for the report itself
// (`<id>`, from the plan's reports). The owner reads one line for both. Only what is shown is joined: the report, its
// digest and what keeps the plan from going live stay as they are.
import type { GapsSection } from './types';

type Gap = GapsSection['items'][number];
/** Every row of the gap report that one line stands for; the line is named after the first. */
export type GapLine = readonly [Gap, ...Gap[]];

const MODULE = 'reports.';

/** The two are one line only when they stand the same. The counts are those of the lines; covered parts are not sent, so their number stays. */
export function gapLines(s: GapsSection): { lines: ReadonlyArray<GapLine>; counts: GapsSection['counts'] } {
  const is = (g: Gap, kind: string) => g.kindKey === `oa.gap.kind.${kind}` && !g.cut;
  const moduleOf = (r: Gap) => (is(r, 'report') ? s.items.find((g) => is(g, 'component') && g.ref === MODULE + r.ref && g.status === r.status) : undefined);
  const joined = new Set(s.items.map(moduleOf));
  const counts = { ...s.counts };
  for (const g of joined) if (g) counts[g.status as keyof typeof counts] = (counts[g.status as keyof typeof counts] ?? 0) - 1;
  const lines = s.items.filter((g) => !joined.has(g)).map((g): GapLine => {
    const made = moduleOf(g);
    return made ? [g, made] : [g];
  });
  return { lines, counts };
}
