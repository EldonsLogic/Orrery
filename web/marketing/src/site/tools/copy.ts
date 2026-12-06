// Copy for the tools and integrations pages: content/tools/tools.json, one en and one ar block (same pattern as
// content/pages). Server only: pages read it at build time and hand the strings to client widgets as props.
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import type { Locale } from '../../i18n';
import type { ReadinessCountry } from './readiness';

export interface FaqItem { q: string; a: string }
export interface CommonCopy {
  eyebrow: string; signoffTitle: string; signoffBody: string; privacy: string; calculate: string; reset: string; resultTitle: string;
  rulesTitle: string; rulesLede: string; ruleCol: string; valueCol: string; sourceCol: string; checkedOn: string;
  confidence: { confirmed: string; recheck: string; assumption: string };
  notModelledTitle: string; faqTitle: string; moreTools: string; openTool: string; inputsTitle: string;
  required: string; invalidAmount: string; invalidRate: string; invalidWhole: string; optional: string; requiredLabel: string; currencyNone: string; currencies: { SA: string; AE: string }; askSesh: string;
}
interface ToolBase { metaTitle: string; metaDescription: string; h1: string; answer: string; notModelled: string[]; faq: FaqItem[] }
export interface VatCopy extends ToolBase {
  modeLabel: string; modes: { add: string; remove: string }; countryLabel: string; countries: { SA: string; AE: string; custom: string };
  customHint: string; amountLabelAdd: string; amountLabelRemove: string; rateLabel: string; net: string; vat: string; gross: string;
  ruleRows: { SA: string; AE: string; rounding: string; roundingValue: string };
}
export interface EosbCopy extends ToolBase {
  countryLabel: string; countries: { AE: string; SA: string }; wageLabel: { AE: string; SA: string }; wageHint: { AE: string; SA: string };
  yearsLabel: string; monthsLabel: string; reasonLabel: string; reasons: { termination: string; resignation: string };
  amount: string; service: string; serviceValue: string; capped: string; notEligible: string; notSupported: string;
  ruleRows: {
    AE1: string; AE2: string; AE3: string; AE4: string; SA1: string; SA2: string; daily: string; dailyValue: string; partial: string; partialValue: string;
    values: { AE1: string; AE2: string; AE3: string; AE4: string; SA1: string; SA2: string };
  };
}
export interface ZakatCopy extends ToolBase {
  equityLabel: string; equityHint: string; financingLabel: string; financingHint: string; deductionsLabel: string; deductionsHint: string; profitLabel: string; profitHint: string;
  shareLabel: string; shareHint: string; yearLabel: string; years: { hijri: string; gregorian: string }; base: string; zakatable: string; zakat: string; floorApplied: string;
  ruleRows: { rate: string; rateValue: string; layout: string; layoutValue: string; owners: string; ownersValue: string };
}
export interface ReadinessCopy extends ToolBase {
  countryLabel: string; countries: Record<ReadinessCountry, string>; revenueLabel: { SA: string; AE: string }; revenueHint: string; checklistTitle: string;
  items: { taxIds: string; numbering: string; structured: string; provider: { SA: string; AE: string; EG: string }; testing: string; owner: string };
  scoreLabel: string; scoreValue: string; bands: { early: string; partway: string; ready: string }; datesTitle: string;
  kinds: { integrate: string; appoint: string; implement: string; inForce: string };
  states: { passed: string; upcoming: string; today: string }; needRevenue: string;
  applicability: { in_force: string; none_published: string; band_not_listed: string; earlier_waves: string };
  noteSA: string; noteAE: string; todayNote: string;
  ruleRows: { SA1: string; SA2: string; AE1: string; AE2: string; EG: string; QA: string; values: { SA1: string; SA2: string; AE1: string; AE2: string; EG: string; QA: string } };
}
export interface IntegrationFamily { id: string; icon: string; status: 'inBuild' | 'planned'; title: string; connects: string; control: string }
export interface IntegrationsCopy {
  metaTitle: string; metaDescription: string; h1: string; answer: string; statusNote: string; directoryTitle: string; jump: string;
  statusLabel: string; statuses: { inBuild: string; planned: string }; connectsLabel: string; controlLabel: string;
  families: IntegrationFamily[]; requestTitle: string; requestBody: string; requestCta: string; faq: FaqItem[];
}
export interface ToolsCopy {
  common: CommonCopy; hub: { lede: string; listTitle: string };
  vat: VatCopy; eosb: EosbCopy; zakat: ZakatCopy; readiness: ReadinessCopy; integrations: IntegrationsCopy;
}

export const TOOL_KEYS = ['vat', 'eosb', 'zakat', 'readiness'] as const;
export type ToolKey = (typeof TOOL_KEYS)[number];
/** Page path to copy key. */
export const TOOL_PATHS: Record<string, ToolKey> = {
  'tools/vat-calculator': 'vat', 'tools/end-of-service-calculator': 'eosb', 'tools/zakat-estimate': 'zakat', 'tools/e-invoicing-readiness': 'readiness',
};

const FILE = ['content', 'marketing/content', 'web/marketing/content'].map((d) => path.join(process.cwd(), d, 'tools', 'tools.json'))
  .find((f) => existsSync(f)) ?? path.join(process.cwd(), 'content', 'tools', 'tools.json');
let cache: Record<Locale, ToolsCopy> | undefined;
export function toolsCopy(locale: Locale): ToolsCopy {
  cache ??= JSON.parse(readFileSync(FILE, 'utf8')) as Record<Locale, ToolsCopy>;
  return cache[locale];
}
export const readToolsFile = () => JSON.parse(readFileSync(FILE, 'utf8')) as Record<Locale, ToolsCopy>;
