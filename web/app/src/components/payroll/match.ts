// WEB-029: does the list of a run agree with what the run states? Only compares what is stored: no pay is worked out.
import type { Line, Run } from './fixture';

export type Mismatch =
  | { key: 'noPeople' }
  | { key: 'headcount'; stated: number; listed: number }
  | { key: 'noTotals' }
  | { key: 'totals'; field: 'gross' | 'deductions' | 'net'; total: string };

/** A stored decimal string as a whole number of ten-thousandths, so that no float is involved. Null: not readable. */
function exact(amount: string): bigint | null {
  const parts = /^(-?\d+)(?:\.(\d{1,4}))?$/.exec(amount);
  return parts ? BigInt(parts[1] + (parts[2] ?? '').padEnd(4, '0')) : null;
}

/** An unreadable amount counts as not matching: the run cannot be approved on it. */
function agrees(total: string, listed: readonly string[]): boolean {
  let sum = BigInt(0);
  for (const amount of listed) {
    const value = exact(amount);
    if (value === null) return false;
    sum += value;
  }
  return exact(total) === sum;
}

const FIELDS = [['gross', 'gross'], ['deductions', 'totalDeductions'], ['net', 'net']] as const;

export function mismatches(run: Run): Mismatch[] {
  if (run.lines.length === 0) return [{ key: 'noPeople' }];
  const found: Mismatch[] = [];
  if (run.lines.length !== run.headcount) found.push({ key: 'headcount', stated: run.headcount, listed: run.lines.length });
  const totals = run.totals;
  if (!totals) return [...found, { key: 'noTotals' }];
  const pays = run.lines.flatMap((l: Line) => (l.pay ? [l.pay] : []));
  for (const [field, inLine] of FIELDS)
    if (!agrees(totals[field], pays.map((p) => p[inLine]))) found.push({ key: 'totals', field, total: totals[field] });
  return found;
}
