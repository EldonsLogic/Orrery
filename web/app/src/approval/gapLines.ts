// WEB-062: the lines under "What is not covered". The gap report (services/discovery/gap_analysis/analyse.py) asks for a
// report twice: once for the module that makes it (`reports.<id>`, from the plan's modules) and once for the report itself
// (`<id>`, from the plan's reports). The owner reads one line for both. Only what is shown is joined: the report, its
// digest and what keeps the plan from going live stay as they are.
import type { GapsSection, SummaryItem } from './types';

type Gap = GapsSection['items'][number];
/** Every row of the gap report that one line stands for; the line is named after the first. */
export type GapLine = readonly [Gap, ...Gap[]];

const MODULE = 'reports.';
/** The module that a Saudi plan names for its e-invoicing. The other countries' plans name none. */
const E_INVOICING: Readonly<Record<string, string>> = { 'einvoicing.zatca_phase1': 'compliance.zatca_sa', 'einvoicing.zatca_phase2': 'compliance.zatca_sa' };

/** The two are one line only when they stand the same, and the counts are those of the lines. Of covered parts only the
 *  number is sent: a report that the plan holds with its module, neither of them on the list, is covered and counts once
 *  too. A list that was cut short cannot show that, so there the number stays. */
export function gapLines(s: GapsSection, plan: ReadonlyArray<Pick<SummaryItem, 'kind' | 'id'>>): { lines: ReadonlyArray<GapLine>; counts: GapsSection['counts'] } {
  const is = (g: Gap, kind: string) => g.kindKey === `oa.gap.kind.${kind}` && !g.cut;
  const moduleOf = (r: Gap) => (is(r, 'report') ? s.items.find((g) => is(g, 'component') && g.ref === MODULE + r.ref && g.status === r.status) : undefined);
  const joined = new Set(s.items.map(moduleOf));
  const counts = { ...s.counts };
  for (const g of joined) if (g) counts[g.status as keyof typeof counts] = (counts[g.status as keyof typeof counts] ?? 0) - 1;
  const inPlan = (kind: string, id: string) => plan.some((x) => x.kind === kind && x.id === id);
  const listed = (kind: string, ref: string) => s.items.some((g) => g.kindKey === `oa.gap.kind.${kind}` && g.ref === ref);
  const covered = plan.filter((x) => x.kind === 'report' && inPlan('component', MODULE + x.id) && !listed('report', x.id) && !listed('component', MODULE + x.id));
  // The module of a tax need that is open is a sample, or needs one, and the need has the line (ADR-0174): it is no covered part.
  const open = s.items.filter((g) => {
    const made = g.status !== 'uncovered' ? undefined : is(g, 'report') ? MODULE + g.ref : is(g, 'compliance') ? E_INVOICING[g.ref] : undefined;
    return made !== undefined && inPlan('component', made) && !listed('component', made);
  });
  if (s.moreItems === 0) counts.covered -= covered.length + open.length;
  const lines = s.items.filter((g) => !joined.has(g)).map((g): GapLine => {
    const made = moduleOf(g);
    return made ? [g, made] : [g];
  });
  return { lines, counts };
}
