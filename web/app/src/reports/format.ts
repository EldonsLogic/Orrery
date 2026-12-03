// Display formatting only. Intl formats the decimal string exactly (no Number conversion, no arithmetic).
export const decimals = (s: string): number => (s.split('.')[1] ?? '').length;

export function figureText(value: string | number, locale: string, system: 'latn' | 'arab'): string {
  const nf = new Intl.NumberFormat(`${locale}-u-nu-${system}`, {
    minimumFractionDigits: typeof value === 'string' ? decimals(value) : 0,
    maximumFractionDigits: typeof value === 'string' ? decimals(value) : 0,
  });
  return nf.format(value as unknown as number); // Intl.NumberFormat v3 accepts a decimal string and keeps every digit
}

export function periodText(period: string, locale: string): string {
  const [y, m] = period.split('-').map(Number);
  return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(y, m - 1, 1)));
}

export function dayText(iso: string, locale: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return new Intl.DateTimeFormat(locale, { dateStyle: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(y, m - 1, d)));
}
