// Money maths for the marketing calculators. Amounts are whole minor units (hundredths) held as bigint, rates are
// basis points (1500 = 15%). No floating point touches a result. Rounding is half up (away from zero for positives).
// Not engine ledger code: these are public estimators, and every page says so.

export const MAX_MAJOR = 1_000_000_000_000n; // 1 trillion: above this we refuse rather than guess

/** Divide n by d (d > 0), rounding half up. */
export function divRound(n: bigint, d: bigint): bigint {
  if (d <= 0n) throw new RangeError('divisor must be positive');
  return (n * 2n + d) / (2n * d);
}

const ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩';
const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹';

/** Turn Arabic-Indic and Persian digits and Arabic separators into ASCII; drops spaces only. Grouping marks are kept (as ",") so a wrong comma is refused, not guessed. */
export function normaliseNumber(input: string): string {
  let out = '';
  for (const ch of input.trim()) {
    const a = ARABIC_DIGITS.indexOf(ch);
    const p = PERSIAN_DIGITS.indexOf(ch);
    if (a >= 0) out += String(a);
    else if (p >= 0) out += String(p);
    else if (ch === '٫') out += '.';
    else if (ch === '٬') out += ',';
    else if (ch === ' ' || ch === '\u00a0' || ch === '\u202f') continue;
    else out += ch;
  }
  return out;
}

/** Integer part with proper thousands groups ("1,234,567") loses its commas; any other comma makes the whole number invalid (null). */
function stripGroups(s: string): string | null {
  const dot = s.indexOf('.');
  const int = dot < 0 ? s : s.slice(0, dot);
  const rest = dot < 0 ? '' : s.slice(dot);
  if (!int.includes(',')) return rest.includes(',') ? null : s;
  if (!/^\d{1,3}(,\d{3})+$/.test(int) || rest.includes(',')) return null;
  return int.replace(/,/g, '') + rest;
}

/** True for a number that is still being typed, such as "1." on the way to "1.5": not valid yet, but not an error either. */
export function isIncompleteDecimal(input: string): boolean {
  const s = normaliseNumber(input);
  const int = s.endsWith('.') ? stripGroups(s.slice(0, -1)) : null;
  return int !== null && /^\d{1,15}$/.test(int);
}

/** An optional field counts as zero only when it is empty. Half-typed ("400000.") or invalid, it has no value yet (parsed is
 *  null) and the result must wait; it never reads as zero. */
export function optionalReady(raw: string, parsed: unknown): boolean {
  return raw.trim() === '' || parsed !== null;
}

/** Parse a non-negative decimal with at most two decimals into minor units. Returns null for anything else. */
export function parseMinor(input: string): bigint | null {
  const s = stripGroups(normaliseNumber(input));
  if (s === null) return null;
  const m = /^(\d{1,15})(?:\.(\d{1,2}))?$/.exec(s);
  if (!m) return null;
  const minor = BigInt(m[1]) * 100n + BigInt((m[2] ?? '').padEnd(2, '0') || '0');
  return minor > MAX_MAJOR * 100n ? null : minor;
}

/** Parse a rate in percent (up to two decimals, 0 to 100) into basis points. */
export function parseRateBp(input: string): number | null {
  const s = stripGroups(normaliseNumber(input));
  if (s === null) return null;
  const m = /^(\d{1,3})(?:\.(\d{1,2}))?$/.exec(s);
  if (!m) return null;
  const bp = Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0') || '0');
  return bp <= 10000 ? bp : null;
}

/** Parse a whole number (years, months). */
export function parseWhole(input: string, max = 100000): number | null {
  const s = stripGroups(normaliseNumber(input));
  if (s === null || !/^\d{1,6}$/.test(s)) return null;
  const n = Number(s);
  return n <= max ? n : null;
}

/** Minor units as a plain "1234.50" string (the page formats it for the locale). */
export function minorToDecimal(minor: bigint): string {
  const neg = minor < 0n;
  const v = neg ? -minor : minor;
  const s = `${v / 100n}.${String(v % 100n).padStart(2, '0')}`;
  return neg ? `-${s}` : s;
}

/** "1,234.50": Western digits for both languages (brand rule), grouped by thousands. */
export function formatMinor(minor: bigint): string {
  const [int, frac] = minorToDecimal(minor).split('.');
  const neg = int.startsWith('-');
  const digits = neg ? int.slice(1) : int;
  return `${neg ? '-' : ''}${digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${frac}`;
}
