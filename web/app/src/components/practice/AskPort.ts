// "Ask your practice company" of the online judge demo (WEB-062): `POST /v1/demo/ask`, same origin, proved by the session cookie.
// The answer is what `ask()` or `answer()` in services/studio/practice/ask.py returns. It is drawn only when it has the whole shape
// the panel reads and says of itself that it is a stand-in; amounts stay text, and a page or question outside the lists is refused.
import { patientFetch } from '../../demo/patient';
import { demoPageOf } from '../../lib/demoPages';
import { CURRENCY, DAY, isMatch, isObject, isOneOf, isText, listOf } from '../../lib/liveData';
import { recordHref } from '../../records/href';
import type { Text } from './port';

export const MAX_QUESTION = 300; // MAX_TEXT in ask.py
/** The longest a page waits for one answer. A busy service is asked again for up to half a minute (demo/patient.ts), and that has to end first: it has its own sentence. */
export const ANSWER_MS = 45_000;
export const QUESTIONS = [
  'sales_month', 'waiting', 'receivables', 'low_stock', 'best_customer', 'largest_order', 'who_approves', 'payables', 'best_item', 'vat_month',
  'sales_waiting', 'purchases_month', 'overdue', 'customer_orders', 'record_state', 'stock_on_hand', 'bank_balance', 'sales_by_customer', 'sales_by_branch',
  'owed_until',
] as const; // IDS in ask.py, in its order
export type QuestionId = (typeof QUESTIONS)[number];
const PAGES = ['home', 'reports', 'purchasing', 'approvals', 'records', 'blueprint', 'reminders', 'inventory', 'accounting'] as const;
type PageId = (typeof PAGES)[number];

export type AskValue = { amount: string; currency: string } | { count: number } | { percent: string } | { text: string };
export type AskRow = { what: string; label: string; value: AskValue | null; note: string; ref?: string; type?: string; date?: string; due?: string; until?: string; level?: number };
/** `level` is the quantity an item is bought again at. `due` is a day that has passed, `until` one that is still ahead. */
export type AskNear = { question: QuestionId; about?: string; label?: string };
export type AskPage = { id: PageId; type?: string; record?: string };
export type AskAnswerData = {
  kind: 'answer';
  by: 'code' | 'ai';
  question: QuestionId;
  title: string;
  figure: AskValue | null;
  text: string;
  how: string;
  rows: AskRow[];
  page: AskPage;
  about: { id: string; name: string } | null;
  near?: AskNear[];
  /** The first and the last day of the practice month. */
  period: [string, string];
};
export type AskWhich = { kind: 'which'; by: 'code' | 'ai'; question: QuestionId; text: string; options: Array<{ about: string; label: string }> };
/** `title` and `page` come with a question about one record that only the whole company has a figure for. */
export type AskCannot = { kind: 'cannot'; text: string; near: AskNear[]; title?: string; page?: AskPage };
/** `aiLimit`: the AI has read its share of this company's questions for today. */
export type AskUnsure = { kind: 'unsure'; near: AskNear[]; aiLimit?: boolean };
export type AskReply = AskAnswerData | AskWhich | AskCannot | AskUnsure;
/** Typed words, or a question of the list from a button; `about` is a customer or a document the service named. */
export type AskRequest = { text: string } | { question: QuestionId; about?: string };

export type Refusal =
  | { kind: 'signedOut' }
  | { kind: 'notApproved' }
  | { kind: 'refused'; message: Text }
  | { kind: 'busy'; /** The visitor's own company is still being made. */ making?: true }
  | { kind: 'dailyLimit' }
  | { kind: 'error' };

const REF = /^[A-Za-z0-9][A-Za-z0-9_./-]{0,63}$/; // ID in month.py
const TYPE = /^[a-z_]{1,64}$/;
const AMOUNT = /^-?\d{1,18}(\.\d{1,6})?$/;
const line = (v: unknown): v is string => isText(v, 600);
const maybe = (v: unknown, ok: (x: unknown) => boolean) => v === undefined || ok(v);

const isValue = (v: unknown): v is AskValue =>
  isObject(v) &&
  ('amount' in v ? isMatch(v.amount, AMOUNT) && isMatch(v.currency, CURRENCY) : 'count' in v ? Number.isSafeInteger(v.count) : 'percent' in v ? isMatch(v.percent, AMOUNT) : line(v.text));
const isRow = (v: unknown): v is AskRow =>
  isObject(v) && line(v.what) && line(v.label) && line(v.note) && (v.value === null || isValue(v.value)) &&
  maybe(v.ref, (x) => isMatch(x, REF)) && maybe(v.type, (x) => isMatch(x, TYPE)) && maybe(v.date, (x) => isMatch(x, DAY)) && maybe(v.due, (x) => isMatch(x, DAY)) && maybe(v.until, (x) => isMatch(x, DAY)) && maybe(v.level, (x) => Number.isSafeInteger(x) && (x as number) >= 0);
const isNear = (v: unknown): v is AskNear =>
  isObject(v) && isOneOf(v.question, QUESTIONS) && maybe(v.about, (x) => isMatch(x, REF)) && maybe(v.label, line);
const isPage = (v: unknown): v is AskPage =>
  isObject(v) && isOneOf(v.id, PAGES) && maybe(v.type, (x) => isMatch(x, TYPE)) && maybe(v.record, (x) => isMatch(x, REF)) && (v.id !== 'records' || v.type !== undefined);
const isOption = (v: unknown): v is { about: string; label: string } => isObject(v) && isMatch(v.about, REF) && line(v.label);

function isReply(v: unknown): v is AskReply {
  if (!isObject(v) || !isStandIn(v)) return false;
  if (v.kind === 'unsure') return listOf(v.near, isNear, 3) && maybe(v.aiLimit, (x) => typeof x === 'boolean');
  if (v.kind === 'cannot') return line(v.text) && listOf(v.near, isNear, 3) && maybe(v.title, line) && maybe(v.page, isPage);
  if (!isOneOf(v.question, QUESTIONS)) return false;
  if (v.kind === 'which') return isOneOf(v.by, ['code', 'ai'] as const) && line(v.text) && listOf(v.options, isOption);
  return (
    v.kind === 'answer' && isOneOf(v.by, ['code', 'ai'] as const) && line(v.title) && line(v.text) && line(v.how) && (v.figure === null || isValue(v.figure)) &&
    listOf(v.rows, isRow, 200) && isPage(v.page) && maybe(v.near, (x) => listOf(x, isNear, 3)) && listOf(v.period, (x): x is string => isMatch(x, DAY), 2) && v.period.length === 2 &&
    (v.about === null || (isObject(v.about) && isMatch(v.about.id, REF) && line(v.about.name)))
  );
}

/** An answer that does not say of itself that it is made up is not drawn. */
export const isStandIn = (v: Record<string, unknown>): boolean => v.standIn === true && v.realSystemBuilt === false;

const isLocal = (v: unknown): v is Text => isObject(v) && line(v.en) && line(v.ar);

/**
 * One call to the demo's own service. Every failure is an answer the screen can show, one that takes too long too; the server's words
 * are shown only for a plan it refused. Whoever passes a signal looks at it afterwards: an aborted call answers with an error as well.
 */
export async function askDemo<T>(path: string, ok: (v: unknown) => v is T, init: RequestInit = {}): Promise<{ kind: 'ready'; data: T } | Refusal> {
  const limit = new AbortController(); // AbortSignal.any is missing in browsers of 2023
  const stop = () => limit.abort();
  let clock: ReturnType<typeof setTimeout> | undefined;
  // Each try, and each wait, has the whole time (as in demo/company.ts): a company being made takes longer than one try may.
  const arm = () => {
    clearTimeout(clock);
    clock = setTimeout(stop, ANSWER_MS);
  };
  arm();
  init.signal?.addEventListener('abort', stop, { once: true });
  try {
    const res = await patientFetch(path, { cache: 'no-store', credentials: 'same-origin', redirect: 'error', ...init, signal: limit.signal }, arm);
    const body: unknown = await res.json().catch(() => null);
    if (res.status === 200) return ok(body) ? { kind: 'ready', data: body } : { kind: 'error' };
    if (res.status === 401) return { kind: 'signedOut' };
    const error = isObject(body) && isObject(body.error) ? body.error : {};
    if (res.status === 429) return error.code === 'daily_limit' ? { kind: 'dailyLimit' } : { kind: 'busy', ...(error.making === true ? { making: true as const } : {}) };
    if (String(error.code).startsWith('PRACTICE-') && isLocal(error.message)) return { kind: 'refused', message: { en: error.message.en, ar: error.message.ar } };
    return res.status === 409 ? { kind: 'notApproved' } : { kind: 'error' };
  } catch {
    return { kind: 'error' };
  } finally {
    clearTimeout(clock);
    init.signal?.removeEventListener('abort', stop);
  }
}

export const sendQuestion = (request: AskRequest, lang: 'en' | 'ar', signal?: AbortSignal) =>
  askDemo('/v1/demo/ask', isReply, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ...request, lang }), signal });

const PATHS: Record<Exclude<PageId, 'records'>, string> = {
  home: '/home/',
  reports: '/reports/',
  purchasing: '/departments/purchasing/',
  approvals: '/approvals/',
  blueprint: '/blueprint/',
  reminders: '/reminders/',
  inventory: '/departments/inventory/',
  accounting: '/departments/accounting/',
};
/** Whether the demo serves this address with the judge's own plan or practice company, and not with a sample company's data. */
const isOwn = (path: string) => {
  const page = demoPageOf(path);
  return page !== undefined && page.ready && (page.group === 'plan' || page.group === 'practice');
};

/** Where the figure can be seen, or null. What waits is also on the practice page, so that page stands in for approvals. */
export function pageLink(page: AskPage): { href: string; name: PageId | 'practice' } | null {
  if (page.id === 'records') return isOwn('/records/') ? { href: recordHref(page.type!, page.record), name: 'records' } : null;
  const href = PATHS[page.id];
  if (isOwn(href)) return { href, name: page.id };
  return page.id === 'approvals' && isOwn('/practice/') ? { href: '/practice/', name: 'practice' } : null;
}
