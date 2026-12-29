// Locale helpers for the viewer view-model. Names of days, months, regions and languages come from Intl,
// so no English word is hard-coded here.
import { listComma } from '../lib/format';
import type { Loc } from './types';

export const pick = (labels: Loc | undefined, locale: string, fallback: string): string => labels?.[locale] ?? labels?.en ?? fallback;

export const joinList = (items: ReadonlyArray<string>, locale: string): string =>
  new Intl.ListFormat(locale, { style: 'long', type: 'conjunction' }).format(items);

const DAY: Readonly<Record<string, number>> = { sun: 7, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
// 2024-01-01 is a Monday, so day n of January 2024 (UTC) is the weekday with that number.
export const dayName = (code: string, locale: string): string => {
  const n = DAY[code];
  return n === undefined ? code : new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2024, 0, n)));
};

export const monthDay = (month: number, day: number, locale: string): string =>
  new Intl.DateTimeFormat(locale, { month: 'long', day: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(2024, month - 1, day)));

// Intl.DisplayNames throws RangeError on a malformed code, so only a two-letter upper-case code is looked up.
export const regionName = (code: string, locale: string): string =>
  /^[A-Z]{2}$/.test(code) ? new Intl.DisplayNames(locale, { type: 'region' }).of(code) ?? code : code;
export const languageName = (code: string, locale: string): string => new Intl.DisplayNames(locale, { type: 'language' }).of(code) ?? code;

const numbers = (locale: string, system: string) => `${locale}-u-nu-${system === 'eastern_arabic' ? 'arab' : 'latn'}`;
/** A decimal that arrives as text, with every digit it has: as a number it would lose those after the sixteenth. */
export const decimalText = (value: string, locale: string, system: string): string =>
  new Intl.NumberFormat(numbers(locale, system), { minimumFractionDigits: value.includes('.') ? 2 : 0, maximumFractionDigits: 6 }).format(value as Intl.StringNumericLiteral);

export const numberText = (value: unknown, locale: string, system: string): string => {
  if (typeof value === 'number') return new Intl.NumberFormat(numbers(locale, system)).format(value);
  if (Array.isArray(value)) return value.map(String).join(listComma(locale));
  return String(value ?? '');
};
