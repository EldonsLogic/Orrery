import { divRound } from './money';
import { ZAKAT } from './rules';

export interface ZakatInput {
  additionsMinor: bigint;       // equity, long-term financing, provisions and similar additions
  deductionsMinor: bigint;      // net fixed assets and other permitted deductions
  adjustedProfitMinor: bigint;  // adjusted net profit for the year, zero if a loss
  ownerShareBp: number;         // share held by Saudi and GCC owners, 0 to 10000
}
export interface ZakatResult { baseMinor: bigint; floorApplied: boolean; zakatableMinor: bigint; zakatMinor: bigint }

/** Estimate only: base = additions + profit - deductions, never below adjusted net profit; 2.5% of the owners' share. */
export function calcZakat(i: ZakatInput): ZakatResult {
  if (i.additionsMinor < 0n || i.deductionsMinor < 0n || i.adjustedProfitMinor < 0n) throw new RangeError('input out of range');
  if (!Number.isInteger(i.ownerShareBp) || i.ownerShareBp < 0 || i.ownerShareBp > 10000) throw new RangeError('share out of range');
  const computed = i.additionsMinor + i.adjustedProfitMinor - i.deductionsMinor;
  const floor = i.adjustedProfitMinor;
  const floorApplied = computed < floor;
  const base = floorApplied ? floor : computed;
  const zakatable = divRound(base * BigInt(i.ownerShareBp), 10000n);
  return { baseMinor: base, floorApplied, zakatableMinor: zakatable, zakatMinor: divRound(zakatable * BigInt(ZAKAT.rateBp), 10000n) };
}
