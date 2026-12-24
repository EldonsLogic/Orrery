// WEB-062: the figures of the judge's practice company, `GET /v1/demo/figures` on the online demo: same origin, proved by
// the session cookie like the practice page. The answer is `figures()` in services/studio/practice/figures.py. Its report
// and department parts are read through the product's own adapters, which check them whole; amounts stay text.
import { DEPARTMENTS_PATH } from '../departments/httpPort';
import { demoPageOf } from '../lib/demoPages';
import { onlineDemo } from '../lib/live';
import { isMatch, isObject, isText, listOf, MONTH, DAY, CURRENCY } from '../lib/liveData';
import { REPORTS_PATH, RUN_PATH } from '../reports/httpPort';
import type { LocalText } from './types';

export const FIGURES_PATH = '/v1/demo/figures';

/** A page shows the practice company only when the demo runs online and lists it as a page of that company. */
export const practiceOn = (path: string) => onlineDemo() && demoPageOf(path)?.group === 'practice';

export type Waiting = { id: string; kind: string; ref: string; party: LocalText; amount: { amount: string; currency: string }; reason: LocalText };
export type PracticeKpi = { id: 'sales_month' | 'receivables' | 'awaiting_approval'; value: { amount: string; currency: string } | { count: number } };
export type Figures = {
  vatRegistered: boolean;
  currency: string;
  period: { period: string; as_of: string };
  waiting: number;
  home: { asOf: string; kpis: PracticeKpi[]; approvals: Waiting[] };
  reports: { reports: unknown[]; results: Record<string, unknown> };
  departments: { departments: string[]; homes: Record<string, unknown> };
};

export type Refusal =
  | { kind: 'signedOut' }
  | { kind: 'notApproved' }
  | { kind: 'refused'; message: LocalText }
  | { kind: 'error' };
export type FiguresAnswer = { kind: 'ready'; data: Figures } | Refusal;

const isLocal = (v: unknown): v is LocalText => isObject(v) && isText(v.en, 600) && isText(v.ar, 600);
const isMoney = (v: unknown) => isObject(v) && isMatch(v.amount, /^-?\d{1,18}(\.\d{1,6})?$/) && isMatch(v.currency, CURRENCY);
const isCount = (v: unknown) => Number.isSafeInteger(v) && (v as number) >= 0;
const isKpi = (v: unknown): v is PracticeKpi =>
  isObject(v) && isObject(v.value) &&
  (v.id === 'awaiting_approval' ? isCount(v.value.count) : (v.id === 'sales_month' || v.id === 'receivables') && isMoney(v.value));
const isWaiting = (v: unknown): v is Waiting =>
  isObject(v) && isText(v.id, 64) && isText(v.kind, 64) && isText(v.ref, 64) && isLocal(v.party) && isMoney(v.amount) && isLocal(v.reason);

function isFigures(v: unknown): boolean {
  if (!isObject(v) || v.standIn !== true || v.realSystemBuilt !== false) return false;
  const { period, home, reports, departments } = v;
  return (
    typeof v.vatRegistered === 'boolean' && isMatch(v.currency, CURRENCY) && isCount(v.waiting) &&
    isObject(period) && isMatch(period.period, MONTH) && isMatch(period.as_of, DAY) &&
    isObject(home) && isMatch(home.asOf, DAY) && listOf(home.kpis, isKpi, 3) && listOf(home.approvals, isWaiting, 200) &&
    isObject(reports) && Array.isArray(reports.reports) && isObject(reports.results) &&
    isObject(departments) && Array.isArray(departments.departments) && isObject(departments.homes)
  );
}

export async function readFigures(signal?: AbortSignal): Promise<FiguresAnswer> {
  try {
    const res = await fetch(FIGURES_PATH, { cache: 'no-store', credentials: 'same-origin', redirect: 'error', signal });
    const body: unknown = await res.json().catch(() => null);
    if (res.status === 200) return isFigures(body) ? { kind: 'ready', data: body as Figures } : { kind: 'error' };
    if (res.status === 401) return { kind: 'signedOut' };
    const error = isObject(body) && isObject(body.error) ? body.error : undefined;
    const message = error && isLocal(error.message) ? error.message : undefined;
    // As on the practice page: a refusal of the plan or the month carries its own words; any other 409 means not approved.
    if (message && String(error?.code).startsWith('PRACTICE-')) return { kind: 'refused', message };
    if (res.status === 409) return { kind: 'notApproved' };
    return message ? { kind: 'refused', message } : { kind: 'error' };
  } catch {
    return { kind: 'error' };
  }
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const own = (all: Record<string, unknown>, key: string, code: string) => (Object.hasOwn(all, key) ? json(all[key]) : json({ code }, 403));

/** The read routes of reports and departments, answered from figures already read: no further request leaves the page. */
export function practiceFetch(data: Figures): typeof fetch {
  return async (path, init) => {
    const at = String(path);
    if (at === REPORTS_PATH) return json({ reports: data.reports.reports });
    if (at === RUN_PATH) return own(data.reports.results, String((JSON.parse(String(init?.body)) as { report_id?: unknown }).report_id), 'RPT-005');
    if (at === DEPARTMENTS_PATH) return json({ departments: data.departments.departments });
    return own(data.departments.homes, at.slice(DEPARTMENTS_PATH.length + 1), 'DEP-001');
  };
}
