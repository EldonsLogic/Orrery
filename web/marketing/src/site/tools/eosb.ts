import { divRound } from './money';
import { EOSB, type EosbCountry } from './rules';

export type EosbReason = 'termination' | 'resignation';
export type EosbResult =
  | { status: 'ok'; amountMinor: bigint; capped: boolean }
  | { status: 'not_eligible' }
  | { status: 'not_supported' };

/** Whole months of service in, minor units of monthly wage in. UAE uses basic wage, Saudi Arabia the last wage. */
export function calcEndOfService(country: EosbCountry, wageMinor: bigint, serviceMonths: number, reason: EosbReason = 'termination'): EosbResult {
  if (wageMinor < 0n || !Number.isInteger(serviceMonths) || serviceMonths < 0) throw new RangeError('input out of range');
  const m = BigInt(serviceMonths);
  if (country === 'AE') {
    const r = EOSB.AE;
    if (serviceMonths < r.minMonths) return { status: 'not_eligible' };
    const first = BigInt(Math.min(serviceMonths, r.firstTierMonths));
    const later = BigInt(Math.max(serviceMonths - r.firstTierMonths, 0));
    const days12 = BigInt(r.firstTierDays) * first + BigInt(r.laterTierDays) * later; // days times twelve
    const raw = divRound(wageMinor * days12, BigInt(12 * r.daysInMonth));
    const cap = wageMinor * BigInt(r.capMonths);
    return raw > cap ? { status: 'ok', amountMinor: cap, capped: true } : { status: 'ok', amountMinor: raw, capped: false };
  }
  if (reason === 'resignation') return { status: 'not_supported' };
  const first = BigInt(Math.min(serviceMonths, EOSB.SA.firstTierMonths));
  const later = m > BigInt(EOSB.SA.firstTierMonths) ? m - BigInt(EOSB.SA.firstTierMonths) : 0n;
  return { status: 'ok', amountMinor: divRound(wageMinor * (first + 2n * later), 24n), capped: false };
}
