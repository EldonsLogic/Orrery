// Pure view logic. Dates are Gregorian ISO strings, read as UTC.
import type { useTranslations } from 'next-intl';
import { monthDays, weekdayOf } from '../../ui/dateLogic';
import type { BoardColumn, Labels, ProjectView, Task } from './fixture';

export type Translate = ReturnType<typeof useTranslations>;
export type Locale = 'ar' | 'en';
export const pick = (labels: Labels, locale: Locale): string => labels[locale] || labels.en || labels.ar;

/** Deny by default: a view shows only when one of the caller's roles is listed on it. */
export const visibleViews = (views: readonly ProjectView[], roleIds: readonly string[]): ProjectView[] =>
  views.filter((v) => v.visibleToRoles.some((r) => roleIds.includes(r)));

/** `other` holds tasks whose status no column lists, so nothing disappears silently. */
export function boardColumns(columns: readonly BoardColumn[], tasks: readonly Task[]) {
  return {
    columns: columns.map((column) => ({ column, tasks: tasks.filter((t) => column.statuses.includes(t.status)) })),
    other: tasks.filter((t) => !columns.some((c) => c.statuses.includes(t.status))),
  };
}

/** The task's date in a view's field; a missing or unreadable one is undefined, so it never reaches the formatter. */
export function dateOf(task: Task, field?: string): string | undefined {
  const value = field ? (task as unknown as Record<string, string | undefined>)[field] : undefined;
  return value && !Number.isNaN(Date.parse(value)) ? value : undefined;
}

const days = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 86_400_000;

/** Bar position in percent of the range [from, to]; both ends of every span are inclusive. */
export function timelineBar(start: string, end: string, from: string, to: string) {
  const total = days(from, to) + 1;
  return { offset: (days(from, start) / total) * 100, size: ((days(start, end) + 1) / total) * 100 };
}

/** First day of the week (0 = Sunday): Saturday in Arabic, Monday in English, as the date picker preview does. */
export const weekStartOf = (locale: Locale): number => (locale === 'ar' ? 6 : 1);

/** The month holding `iso` as weeks of seven cells starting on `weekStart`; null pads the ends. */
export function monthWeeks(iso: string, weekStart: number): Array<Array<string | null>> {
  const month = monthDays(iso, 'gregorian');
  const cells: Array<string | null> = [...Array<null>((weekdayOf(month[0]!) - weekStart + 7) % 7).fill(null), ...month];
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
}

export const formatDate = (iso: string, locale: Locale, options: Intl.DateTimeFormatOptions): string =>
  new Intl.DateTimeFormat(`${locale}-u-ca-gregory-nu-latn`, { ...options, timeZone: 'UTC' }).format(new Date(`${iso}T00:00:00Z`));
