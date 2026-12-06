import { EINVOICE, type Milestone } from './rules';

export type ReadinessCountry = 'SA' | 'AE' | 'EG' | 'QA';
export type ItemId = 'taxIds' | 'numbering' | 'structured' | 'provider' | 'testing' | 'owner';
export type MilestoneState = 'passed' | 'upcoming' | 'today';
export interface DatedMilestone { id: string; date: string; kind: Milestone['kind']; state: MilestoneState; daysAway: number }
/** none_published: no mandate found. band_not_listed: revenue below every published SA wave band. earlier_waves: revenue above SAR 375,000 (the Wave 24 line, 2022 to 2024): Wave 24 or an earlier wave, whose dates have passed, or Wave 25 for a firm that first passed the line in 2025, so no single date is shown. */
export type Applicability = 'in_force' | 'dated' | 'none_published' | 'band_not_listed' | 'earlier_waves';
export interface Obligation { applicability: Applicability; milestones: DatedMilestone[] }
export interface Readiness { obligation: Obligation; items: ItemId[]; checked: number; total: number; percent: number; band: 'early' | 'partway' | 'ready' }

const DAY = 86_400_000;
const utcDay = (iso: string) => Date.parse(`${iso}T00:00:00Z`);

export function dateMilestone(m: Milestone, todayIso: string): DatedMilestone {
  const daysAway = Math.round((utcDay(m.date) - utcDay(todayIso)) / DAY);
  return { id: m.id, date: m.date, kind: m.kind, daysAway, state: daysAway < 0 ? 'passed' : daysAway === 0 ? 'today' : 'upcoming' };
}

/** Revenue in minor units of the local currency (SAR for SA, AED for AE). todayIso is YYYY-MM-DD. */
export function obligationFor(country: ReadinessCountry, revenueMinor: bigint | null, todayIso: string): Obligation {
  const dated = (ms: Milestone[]): Obligation => ({ applicability: 'dated', milestones: ms.map((m) => dateMilestone(m, todayIso)) });
  switch (country) {
    case 'SA': {
      const r = EINVOICE.SA;
      if (revenueMinor === null) return { applicability: 'dated', milestones: [] };
      if (revenueMinor > r.thresholdWave24Minor) return { applicability: 'earlier_waves', milestones: [] };
      if (revenueMinor > r.thresholdWave25Minor) return dated([r.wave25]);
      return { applicability: 'band_not_listed', milestones: [] };
    }
    case 'AE':
      if (revenueMinor === null) return { applicability: 'dated', milestones: [] };
      return dated(revenueMinor >= EINVOICE.AE.largeThresholdMinor ? EINVOICE.AE.large : EINVOICE.AE.small);
    case 'EG':
      return { applicability: 'in_force', milestones: [dateMilestone(EINVOICE.EG.inForce, todayIso)] };
    case 'QA':
      return { applicability: 'none_published', milestones: [] };
  }
}

/** The checklist is the same shape everywhere; Qatar has no provider step because no mandate was found. */
export const itemsFor = (country: ReadinessCountry): ItemId[] =>
  country === 'QA' ? ['taxIds', 'numbering', 'structured', 'testing', 'owner'] : ['taxIds', 'numbering', 'structured', 'provider', 'testing', 'owner'];

export function assess(country: ReadinessCountry, revenueMinor: bigint | null, done: ReadonlySet<ItemId>, todayIso: string): Readiness {
  const items = itemsFor(country);
  const checked = items.filter((i) => done.has(i)).length;
  const percent = Math.round((checked * 100) / items.length);
  return { obligation: obligationFor(country, revenueMinor, todayIso), items, checked, total: items.length, percent, band: percent < 40 ? 'early' : checked < items.length ? 'partway' : 'ready' };
}
