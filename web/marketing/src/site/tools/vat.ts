import { MAX_MAJOR, divRound } from './money';

export type VatMode = 'add' | 'remove';
export interface VatResult { netMinor: bigint; vatMinor: bigint; grossMinor: bigint }

/** add: the amount is before VAT. remove: the amount already includes VAT. */
export function calcVat(amountMinor: bigint, rateBp: number, mode: VatMode): VatResult {
  if (amountMinor < 0n || amountMinor > MAX_MAJOR * 100n) throw new RangeError('amount out of range');
  if (!Number.isInteger(rateBp) || rateBp < 0 || rateBp > 10000) throw new RangeError('rate out of range');
  const rate = BigInt(rateBp);
  if (mode === 'add') {
    const vat = divRound(amountMinor * rate, 10000n);
    return { netMinor: amountMinor, vatMinor: vat, grossMinor: amountMinor + vat };
  }
  const net = divRound(amountMinor * 10000n, 10000n + rate);
  return { netMinor: net, vatMinor: amountMinor - net, grossMinor: amountMinor };
}
