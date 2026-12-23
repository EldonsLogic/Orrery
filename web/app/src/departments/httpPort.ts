import { DAY, ID, isFigure, isGroupKey, isMatch, isObject, isOneOf, isText, ListRefused, listOf, METRIC, MONTH, requestJson, type HttpOptions } from '../lib/liveData';
import en from './messages/en.json';
import type { AttentionItem, DepartmentHome, DepartmentId, DepartmentsPort, HomeAnswer, HomeFigure, QuickAction, RecentRecord } from './types';

// Served by services/operate/readroutes (OPR-046, contracts/report-routes.md), off in deployed environments (ADR-0126 item 15). Bodies are untrusted and checked whole: one bad part refuses all.
export const DEPARTMENTS_PATH = '/v1/departments';

const IDS: ReadonlyArray<DepartmentId> = ['sales', 'purchasing', 'inventory', 'accounting'];
export const CODES = ['DEP-001', 'DEP-002', 'DEP-003'];
const KEY = /^[a-z0-9_]{1,64}$/;

const isDepartment = (v: unknown): v is DepartmentId => isOneOf(v, IDS);
const isFigureRow = (f: unknown): f is HomeFigure =>
  isObject(f) && isMatch(f.metric_id, METRIC) && isMatch(f.label_key, /^metrics\.[a-z0-9_.]{1,100}$/) && !isGroupKey(en, f.label_key) &&
  isFigure(f.unit, f.value, f.currency) && isObject(f.basis) && Object.keys(f.basis).length === 1 && (isMatch(f.basis.period, MONTH) || isMatch(f.basis.as_of, DAY));
const isAttention = (a: unknown): a is AttentionItem =>
  isObject(a) && isMatch(a.key, KEY) && isMatch(a.entity, ID) && Number.isSafeInteger(a.count) && (a.count as number) >= 0;
const isQuick = (q: unknown): q is QuickAction => isObject(q) && isMatch(q.key, KEY) && isMatch(q.entity, ID);
const isRecent = (r: unknown): r is RecentRecord =>
  isObject(r) && isMatch(r.entity, ID) && isText(r.id, 64) && isText(r.title) && isText(r.state, 64) && isMatch(r.state_key, KEY);

export function createHttpDepartmentsPort(opts: HttpOptions = {}): DepartmentsPort {
  return {
    async list() {
      const a = await requestJson(DEPARTMENTS_PATH, opts, CODES);
      if (a.ok && isObject(a.body) && listOf(a.body.departments, isDepartment)) return a.body.departments;
      throw new ListRefused(a.ok ? 'other' : a.code, a.ok ? undefined : a.retryAfter);
    },
    async home(id) {
      const a = await requestJson(`${DEPARTMENTS_PATH}/${id}`, opts, CODES);
      if (!a.ok) return a as HomeAnswer;
      const h = a.body;
      return isObject(h) && h.id === id && listOf(h.visibleToRoles, (r): r is string => isMatch(r, ID)) &&
        listOf(h.figures, isFigureRow) && listOf(h.attention, isAttention) && listOf(h.quick, isQuick) && listOf(h.recent, isRecent)
        ? { ok: true, home: h as unknown as DepartmentHome }
        : { ok: false, code: 'other' };
    },
  };
}
