// WEB-062: the figures of the judge's practice company, `GET /v1/demo/figures` on the online demo: same origin, proved by
// the session cookie like the practice page. The answer is `figures()` in services/studio/practice/figures.py. Its report
// and department parts are read through the product's own adapters, which check them whole; amounts stay text.
import { readCompany, type Refusal } from '../demo/company';
import { DEPARTMENTS_PATH } from '../departments/httpPort';
import { demoPageOf } from '../lib/demoPages';
import { onlineDemo } from '../lib/live';
import { isMatch, isObject, isText, listOf, MONTH, DAY, CURRENCY } from '../lib/liveData';
import { REPORTS_PATH, RUN_PATH } from '../reports/httpPort';
import type { LocalText } from './types';

/** A page shows the practice company only when the demo runs online and lists it as a page of that company. */
export const practiceOn = (path: string) => onlineDemo() && demoPageOf(path)?.group === 'practice';

export type Waiting = { id: string; kind: string; ref: string; party: LocalText; amount: { amount: string; currency: string }; reason: LocalText };
type Exact = { amount: string; currency: string };
export type PracticeKpi = { id: 'sales_month' | 'receivables' | 'awaiting_approval'; value: Exact | { count: number }; waiting?: Exact; overdue?: number };
export type Figures = {
  vatRegistered: boolean;
  currency: string;
  period: { period: string; as_of: string };
  waiting: number;
  // The parts marked unknown are absent in an older stored answer; practiceParts.ts checks each where it is drawn.
  names?: unknown;
  home: { asOf: string; kpis: PracticeKpi[]; approvals: Waiting[]; cash?: unknown };
  reports: { reports: unknown[]; results: Record<string, unknown>; tables?: unknown; without?: unknown; waiting?: unknown };
  departments: { departments: string[]; homes: Record<string, unknown>; tables?: unknown; waiting?: unknown };
};

export type FiguresAnswer = { kind: 'ready'; data: Figures } | Refusal;

export const isLocal = (v: unknown): v is LocalText => isObject(v) && isText(v.en, 600) && isText(v.ar, 600);
/** The most an amount may hold, here and on the practice page. */
export const AMOUNT = /^-?\d{1,18}(\.\d{1,6})?$/;
const isMoney = (v: unknown) => isObject(v) && isMatch(v.amount, AMOUNT) && isMatch(v.currency, CURRENCY);
const isCount = (v: unknown) => Number.isSafeInteger(v) && (v as number) >= 0;
const isKpi = (v: unknown): v is PracticeKpi =>
  isObject(v) && isObject(v.value) && (v.waiting === undefined || isMoney(v.waiting)) && (v.overdue === undefined || isCount(v.overdue)) &&
  (v.id === 'awaiting_approval' ? isCount(v.value.count) : (v.id === 'sales_month' || v.id === 'receivables') && isMoney(v.value));
const isWaiting = (v: unknown): v is Waiting =>
  isObject(v) && isText(v.id, 64) && isText(v.kind, 64) && isText(v.ref, 64) && isLocal(v.party) && isMoney(v.amount) && isLocal(v.reason);

function isFigures(v: unknown): boolean {
  if (!isObject(v) || v.standIn !== true || v.realSystemBuilt !== false) return false;
  const { period, home, reports, departments } = v;
  return (
    typeof v.vatRegistered === 'boolean' && isMatch(v.currency, CURRENCY) && isCount(v.waiting) &&
    isObject(period) && isMatch(period.period, MONTH) && isMatch(period.as_of, DAY) &&
    isObject(home) && isMatch(home.asOf, DAY) && listOf(home.kpis, isKpi, 3) && listOf(home.approvals, isWaiting, 200) && (home.approvals as unknown[]).length === v.waiting &&
    isObject(reports) && Array.isArray(reports.reports) && isObject(reports.results) &&
    isObject(departments) && Array.isArray(departments.departments) && isObject(departments.homes)
  );
}

export const readFigures = (signal?: AbortSignal): Promise<FiguresAnswer> => readCompany<Figures>('figures', isFigures, signal);

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

/**
 * The read routes of reports and departments, answered from the figures. The first answer for a report or department is
 * the one the page loaded with; asking again (Refresh, or coming back to it) reads the figures again.
 */
export function practiceFetch(first: Figures, onFresh?: (data: Figures) => void): typeof fetch {
  let data = first;
  const served = new Set<string>();
  let asked = 0;
  let held = 0; // the number of the read `data` came from: an older answer that arrives late does not replace it
  const one = async (key: string, pick: () => Record<string, unknown>, unknown: string, failed: string, signal?: AbortSignal | null) => {
    const at = key.slice(key.indexOf(' ') + 1);
    if (served.has(key)) {
      const mine = ++asked;
      const answer = await readFigures(signal ?? undefined); // the page's own time limit
      if (answer.kind === 'signedOut') return json({ code: 'denied' }, 401);
      if (answer.kind !== 'ready') return json({ code: failed }, 503);
      if (mine > held) {
        held = mine;
        data = answer.data;
        onFresh?.(data);
      }
    }
    served.add(key);
    return Object.hasOwn(pick(), at) ? json(pick()[at]) : json({ code: unknown }, 403);
  };
  return async (path, init) => {
    const at = String(path);
    if (at === REPORTS_PATH) return json({ reports: data.reports.reports });
    if (at === DEPARTMENTS_PATH) return json({ departments: data.departments.departments });
    if (at === RUN_PATH) {
      const id = String((JSON.parse(String(init?.body)) as { report_id?: unknown }).report_id);
      return one(`report ${id}`, () => data.reports.results, 'RPT-005', 'RPT-007', init?.signal);
    }
    return one(`department ${at.slice(DEPARTMENTS_PATH.length + 1)}`, () => data.departments.homes, 'DEP-001', 'DEP-003', init?.signal);
  };
}
