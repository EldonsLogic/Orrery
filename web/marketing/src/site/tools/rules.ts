// The rules the calculators use, with where each came from. Source of truth for every number on the tools pages.
// Facts and confidence tags come from docs/research/marketing-country-facts.md (access date 2026-11-29).
// confirmed = the official page itself states it. recheck = seen only as an excerpt of an official document.
// assumption = our modelling choice, not stated by a source we read. Nothing here is accountant-approved yet.

export type Confidence = 'confirmed' | 'recheck' | 'assumption';
export interface Source { ref: string; url: string; confidence: Confidence; checkedOn: string }

export const CHECKED_ON = '2026-11-29';

export const VAT = {
  SA: { rateBp: 1500, source: { ref: 'ZATCA', url: 'https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/Guideline-for-Tax-Invoicing-and-Records-under-VAT-Provisions.pdf', confidence: 'recheck', checkedOn: CHECKED_ON } },
  AE: { rateBp: 500, source: { ref: 'FTA', url: 'https://tax.gov.ae/en/taxes/vat.aspx', confidence: 'confirmed', checkedOn: CHECKED_ON } },
} as const satisfies Record<string, { rateBp: number; source: Source }>;
export type VatCountry = keyof typeof VAT;

export const EOSB = {
  AE: {
    // Article 51, Federal Decree-Law 33 of 2021 via u.ae: basic wage only, one year minimum, two years' wage cap. u.ae does
    // not state the basic/30 daily rate or that the cap is on basic wage: those are our assumptions (dailySource).
    firstTierMonths: 60, firstTierDays: 21, laterTierDays: 30, minMonths: 12, capMonths: 24, daysInMonth: 30,
    dailySource: { ref: '', url: '', confidence: 'assumption', checkedOn: CHECKED_ON } as Source,
    source: { ref: 'MoHRE via u.ae', url: 'https://u.ae/en/information-and-services/jobs/Sector-of-employment/employment-in-the-private-sector/end-of-service-benefits-for-employees-in-the-private-sector', confidence: 'confirmed', checkedOn: CHECKED_ON },
  },
  SA: {
    // Half a month's wage per year for the first five years, a month per year after. Full award (employer ends the
    // contract or it ends on its term). The resignation scale (Article 85) is not modelled: not yet checked by an accountant.
    firstTierMonths: 60,
    source: { ref: 'HRSD, Labor Law', url: 'https://www.hrsd.gov.sa/sites/default/files/2023-02/Labor.pdf', confidence: 'recheck', checkedOn: CHECKED_ON },
  },
} as const;
export type EosbCountry = keyof typeof EOSB;

export const ZAKAT = {
  rateBp: 250, // 2.5% for a Hijri year
  // A Gregorian year is longer than a Hijri year, so the rate is scaled by days: 2.5% x 365/354 = 2.5777% (ZATCA
  // regulations Article 15(2); General Guideline). A 366-day year gives 2.5847% and is not modelled. ZATCA may multiply by the
  // rounded 2.5777% (UNVERIFIED, General Guideline not opened); we use the exact fraction.
  gregorianDays: 365n, hijriDays: 354n,
  source: { ref: 'ZATCA, Zakat implementing regulations', url: 'https://zatca.gov.sa/en/RulesRegulations/Documents/ZAKAT%20COLLECTION.pdf', confidence: 'recheck', checkedOn: CHECKED_ON } as Source,
  // The base layout (equity plus capped financing plus profit, less deductions, generally not below adjusted net profit) is a simplification we chose.
  baseModel: { ref: 'Seshna estimate layout', url: '', confidence: 'assumption', checkedOn: CHECKED_ON } as Source,
} as const;

export interface Milestone { id: string; date: string; kind: 'integrate' | 'appoint' | 'implement' | 'inForce' }
export const EINVOICE = {
  SA: {
    thresholdWave24Minor: 37_500_000n, // SAR 375,000
    thresholdWave25Minor: 18_750_000n, // SAR 187,500
    wave24: { id: 'wave24', date: '2026-06-30', kind: 'integrate' } as Milestone,
    wave25: { id: 'wave25', date: '2027-02-01', kind: 'integrate' } as Milestone,
    source: { ref: 'ZATCA roll-out phases and wave notices', url: 'https://zatca.gov.sa/en/MediaCenter/News/Pages/Wave25-E-invoicing.aspx', confidence: 'confirmed', checkedOn: CHECKED_ON } as Source,
  },
  AE: {
    largeThresholdMinor: 5_000_000_000n, // AED 50,000,000
    large: [{ id: 'appointLarge', date: '2026-10-30', kind: 'appoint' }, { id: 'implementLarge', date: '2027-01-01', kind: 'implement' }] as Milestone[],
    small: [{ id: 'appointSmall', date: '2027-03-31', kind: 'appoint' }, { id: 'implementSmall', date: '2027-07-01', kind: 'implement' }] as Milestone[],
    source: { ref: 'MoF and FTA e-invoicing notices', url: 'https://tax.gov.ae/en/taxes/Vat/uae.einvoicing.aspx', confidence: 'confirmed', checkedOn: CHECKED_ON } as Source,
  },
  EG: {
    inForce: { id: 'egInForce', date: '2022-12-15', kind: 'inForce' } as Milestone,
    source: { ref: 'ETA', url: 'https://www.eta.gov.eg/en/home', confidence: 'confirmed', checkedOn: CHECKED_ON } as Source,
  },
  QA: {
    source: { ref: 'GTA', url: 'https://gta.gov.qa/en/laws', confidence: 'recheck', checkedOn: CHECKED_ON } as Source,
  },
} as const;
