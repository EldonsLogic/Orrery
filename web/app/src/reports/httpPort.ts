import { CURRENCY, DAY, ID, isFigure, isGroupKey, isMatch, isObject, isOneOf, isText, ListRefused, listOf, METRIC, MONTH, requestJson, type HttpOptions } from '../lib/liveData';
import en from './messages/en.json';
import type { ReportDefinition, ReportResult, ReportsPort, ResultRow } from './types';

// Served by services/operate/readroutes (OPR-046, contracts/report-routes.md), off in deployed environments (ADR-0126 item 15). Bodies are untrusted and checked whole: one bad part refuses all.
export const REPORTS_PATH = '/v1/reports';
export const RUN_PATH = '/v1/reports/run';

export const CODES = ['RPT-001', 'RPT-002', 'RPT-003', 'RPT-004', 'RPT-005', 'RPT-007'];
const DISPLAYS = ['table', 'kpi', 'line', 'bar', 'pie'] as const;

const isLabels = (v: unknown) => isObject(v) && isText(v.ar) && isText(v.en);

const isDefinition = (d: unknown): d is ReportDefinition =>
  isObject(d) && isMatch(d.id, ID) && isOneOf(d.kind, ['report', 'dashboard']) && isLabels(d.labels) &&
  listOf(d.metrics, (m): m is object => isObject(m) && isMatch(m.ref, METRIC), 20) &&
  listOf(d.visibleToRoles, (r): r is string => isMatch(r, ID));

// The view formats these, so each must have its own shape; other keys are never shown.
const PARAM: Record<string, RegExp> = { period: MONTH, as_of: DAY, currency: CURRENCY };
const isParams = (v: unknown) => isObject(v) && Object.entries(v).every(([k, p]) => Object.hasOwn(PARAM, k) && isMatch(p, PARAM[k]));

const isRow = (r: unknown): r is ResultRow =>
  isObject(r) && isMatch(r.metric_id, METRIC) && isMatch(r.label_key, /^metrics\.[a-z0-9_.]{1,100}$/) && !isGroupKey(en, r.label_key) &&
  isOneOf(r.display, DISPLAYS) && isFigure(r.unit, r.value, r.currency) &&
  isParams(r.params) && Number.isSafeInteger(r.watermark);

export function createHttpReportsPort(opts: HttpOptions = {}): ReportsPort {
  return {
    async list(onCut) {
      const a = await requestJson(REPORTS_PATH, opts, CODES);
      if (a.ok && isObject(a.body) && listOf(a.body.reports, isDefinition) && (a.body.more === undefined || a.body.more === true)) {
        if (a.body.more) onCut?.();
        return a.body.reports;
      }
      throw new ListRefused(a.ok ? 'other' : a.code, a.ok ? undefined : a.retryAfter);
    },
    async run(reportId, { period, as_of }) {
      // The currency is the tenant's, chosen by the server: it is not sent.
      const a = await requestJson(RUN_PATH, opts, CODES, { report_id: reportId, period, as_of });
      if (!a.ok) return a;
      const b = a.body;
      // A figure for another month or day than the one asked for is refused.
      const asked = (r: ResultRow) => (r.params.period ?? period) === period && (r.params.as_of ?? as_of) === as_of;
      return isObject(b) && b.report_id === reportId && isLabels(b.labels) && (b.branch === undefined || isLabels(b.branch)) && listOf(b.rows, isRow, 20) && b.rows.every(asked)
        ? { ok: true, result: b as unknown as ReportResult }
        : { ok: false, code: 'other' };
    },
  };
}
