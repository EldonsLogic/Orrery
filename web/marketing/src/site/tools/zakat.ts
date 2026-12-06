import { divRound } from './money';
import { ZAKAT } from './rules';

export interface ZakatInput {
  equityMinor: bigint;          // equity at the start of the year, provisions and similar additions (not this year's profit)
  financingMinor: bigint;       // long-term financing: added only up to the deductions (Articles 23(2) and 25(4))
  deductionsMinor: bigint;      // net fixed assets and other permitted deductions
  adjustedProfitMinor: bigint;  // adjusted net profit for the year, zero if a loss
  ownerShareBp: number;         // share held by Saudi and GCC owners, 0 to 10000
  yearBasis?: YearBasis;        // length of the accounting year; hijri (default) or gregorian
}
export type YearBasis = 'hijri' | 'gregorian';
export interface ZakatResult { baseMinor: bigint; floorApplied: boolean; zakatableMinor: bigint; zakatMinor: bigint }

/** Estimate only: base = equity + min(financing, deductions) + profit - deductions, never below adjusted net profit (the regulations allow a lower figure in some cases, Article 27(2), not computed); 2.5% of the owners' share for a Hijri year, scaled by 365/354 for a Gregorian year. */
export function calcZakat(i: ZakatInput): ZakatResult {
  if (i.equityMinor < 0n || i.financingMinor < 0n || i.deductionsMinor < 0n || i.adjustedProfitMinor < 0n) throw new RangeError('input out of range');
  if (!Number.isInteger(i.ownerShareBp) || i.ownerShareBp < 0 || i.ownerShareBp > 10000) throw new RangeError('share out of range');
  const financingAdded = i.financingMinor < i.deductionsMinor ? i.financingMinor : i.deductionsMinor;
  const computed = i.equityMinor + financingAdded + i.adjustedProfitMinor - i.deductionsMinor;
  const floor = i.adjustedProfitMinor;
  const floorApplied = computed < floor;
  const base = floorApplied ? floor : computed;
  const zakatable = divRound(base * BigInt(i.ownerShareBp), 10000n);
  const days = i.yearBasis === 'gregorian' ? ZAKAT.gregorianDays : ZAKAT.hijriDays;
  const zakat = divRound(zakatable * BigInt(ZAKAT.rateBp) * days, 10000n * ZAKAT.hijriDays);
  return { baseMinor: base, floorApplied, zakatableMinor: zakatable, zakatMinor: zakat };
}
