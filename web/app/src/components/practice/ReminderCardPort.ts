// Payment reminder drafts of the online judge demo (WEB-062): `GET /v1/demo/reminders`, same origin, proved by the session cookie.
// With `?on=YYYY-MM-DD` it is a look ahead: the drafts of a day after the month's last one, if nobody paid until then.
// The answer is what `reminders()` in services/studio/practice/reminders.py returns, drawn only when it has the whole shape the card reads.
import { CURRENCY, DAY, isMatch, isObject, isOneOf, isText, listOf } from '../../lib/liveData';
import { askDemo, isStandIn } from './AskPort';
import type { Text } from './port';

export type ReminderDraft = {
  invoice: string;
  partyName: Text;
  amount: string;
  currency: string;
  dueDate: string;
  lang: 'en' | 'ar';
  subject: Text;
  text: Text;
  paymentsWaiting: Array<{ id: string; amount: string }>;
};
export type Reminders = {
  asOf: string;
  label: Text;
  drafts: ReminderDraft[];
  empty: null | { reason: 'none_entered' | 'none_late'; waiting: number; next: null | { invoice: string; dueDate: string } };
  /** A later day that has drafts, named only when nothing is late yet. */
  ahead?: string;
  /** Both, or neither: the day a look ahead was asked for. */
  on?: string;
  lookAhead?: true;
};

const REF = /^[A-Za-z0-9][A-Za-z0-9_./-]{0,63}$/;
const AMOUNT = /^\d{1,18}(\.\d{1,6})?$/;
const isLocal = (v: unknown, max = 600): v is Text => isObject(v) && isText(v.en, max) && isText(v.ar, max);
const isPayment = (v: unknown): v is { id: string; amount: string } => isObject(v) && isMatch(v.id, REF) && isMatch(v.amount, AMOUNT);
const isDraft = (v: unknown): v is ReminderDraft =>
  isObject(v) && isMatch(v.invoice, REF) && isLocal(v.partyName) && isMatch(v.amount, AMOUNT) && isMatch(v.currency, CURRENCY) && isMatch(v.dueDate, DAY) &&
  isOneOf(v.lang, ['en', 'ar'] as const) && isLocal(v.subject) && isLocal(v.text, 4000) && listOf(v.paymentsWaiting, isPayment);
const isEmpty = (v: unknown) =>
  isObject(v) && isOneOf(v.reason, ['none_entered', 'none_late'] as const) && Number.isSafeInteger(v.waiting) &&
  (v.next === null || (isObject(v.next) && isMatch(v.next.invoice, REF) && isMatch(v.next.dueDate, DAY)));

const isAfter = (day: unknown, asOf: string) => isMatch(day, DAY) && day > asOf;

function isReminders(v: unknown): v is Reminders {
  return (
    isObject(v) && isStandIn(v) && isMatch(v.asOf, DAY) && isLocal(v.label) && listOf(v.drafts, isDraft, 200) &&
    // no drafts comes with its reason, and a reason never stands beside drafts
    (v.drafts.length ? v.empty === null : isEmpty(v.empty)) &&
    (v.on === undefined ? v.lookAhead === undefined : v.lookAhead === true && isAfter(v.on, v.asOf)) &&
    // a day is offered only at the month's end, when nothing is late there
    (v.ahead === undefined || (v.on === undefined && !v.drafts.length && (v.empty as { reason?: unknown }).reason === 'none_late' && isAfter(v.ahead, v.asOf)))
  );
}

/** The drafts at the month's end, or those of the day `on`. An answer for another day than the one asked for is not drawn. */
export const readReminders = (signal?: AbortSignal, on?: string) =>
  askDemo(
    on === undefined ? '/v1/demo/reminders' : `/v1/demo/reminders?on=${encodeURIComponent(on)}`,
    (v: unknown): v is Reminders => isReminders(v) && v.on === on,
    { signal },
  );
