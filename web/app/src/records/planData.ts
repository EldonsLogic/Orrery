// WEB-062: the records of the judge's own practice company: `GET /v1/demo/records` (services/studio/practice/records.py), same
// origin, proved by the session cookie. Checked before it is drawn. What the visitor adds or changes is laid over it from this
// tab's sessionStorage; it is never sent. Amounts stay text and none is worked out here.
import { readCompany, type Refusal, type Text } from '../demo/company';
import { SEEN } from '../demo/visit';
import { executable } from './actions';
import { checkCell, type StoreRules } from './importModel';
import type { ListModel } from './listModel';
import type { SubmitRequest, SubmitResult } from './submitAction';
import type { EntityDef, FieldDef, Loc, Money, RecordRow, RecordsData } from './types';

type Rows = Record<string, ReadonlyArray<RecordRow>>;
export type PlanRecords = Omit<RecordsData, 'rows'> & {
  planDigest: string; period: [string, string]; currency: string; roles: ReadonlyArray<{ id: string; labels: Loc }>; rows: Rows;
};
/** Why a record waits, in the reader's language, once `planView` has read it. */
export type Waiting = { reason: string; approvers: ReadonlyArray<string> };
export type PlanAnswer = { kind: 'ready'; data: PlanRecords } | Refusal;

const is = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const each = (v: unknown, ok: (x: Record<string, unknown>) => boolean): boolean => Array.isArray(v) && v.every((x) => is(x) && ok(x));
const text = (v: unknown): v is Text => is(v) && typeof v.en === 'string' && typeof v.ar === 'string';
const named = (x: Record<string, unknown>) => typeof x.id === 'string' && text(x.labels);

// Larger than a month of this practice company can hold: an id of 64, a text of 600, 18 digits of an amount, a list of 5,000.
const sized = (v: unknown, key = ''): boolean => {
  if (typeof v === 'string') return v.length <= (key === 'id' ? 64 : 600);
  if (Array.isArray(v)) return v.length <= 5000 && v.every((x) => sized(x));
  if (!is(v)) return true;
  if (typeof v.currency === 'string' && typeof v.value === 'string' && !/^-?\d{1,18}(\.\d{1,6})?$/.test(v.value)) return false;
  return Object.entries(v).every(([k, x]) => sized(x, k));
};

const sound = (b: unknown): boolean =>
  sized(b) && is(b) && b.standIn === true && b.realSystemBuilt === false && typeof b.planDigest === 'string' && /^[A-Z]{3}$/.test(String(b.currency)) &&
  Array.isArray(b.period) && b.period.length === 2 && b.period.every((d) => /^\d{4}-\d{2}-\d{2}$/.test(String(d))) &&
  each(b.entities, (e) => named(e) && typeof e.kind === 'string' && each(e.fields, (f) => named(f) && typeof f.type === 'string')) &&
  each(b.workflows, (w) => typeof w.id === 'string' && typeof w.entity === 'string' && each(w.states, named)) && each(b.roles, named) &&
  each(b.tools, (t) => typeof t.name === 'string' && typeof t.entity === 'string' && is(t.requires) && Array.isArray(t.requires.roles)) &&
  is(b.rows) && Object.values(b.rows).every((rows) => each(rows, (r) => typeof r.id === 'string'));

export const readPlanRecords = (signal?: AbortSignal): Promise<PlanAnswer> => readCompany<PlanRecords>('records', sound, signal);

// ---- what this visitor added or changed ----
export type Visit = Rows; // whole rows, by record type
const KEY = 'seshna.demo.records.v1';

/** What storage holds is not trusted, and it counts only for the plan it was made for. */
export function readVisit(planDigest: string): Visit {
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
    if (!is(kept) || kept.planDigest !== planDigest || !is(kept.rows)) return {};
    return Object.fromEntries(Object.entries(kept.rows).filter(([, rows]) => each(rows, (r) => typeof r.id === 'string'))) as Visit;
  } catch {
    return {};
  }
}
/** What this tab holds of a visit, and which plan's building steps were already played. */
export function forgetVisit(): void {
  try {
    sessionStorage.removeItem(KEY);
    localStorage.removeItem(SEEN);
  } catch { /* no storage, nothing kept */ }
}

const read = (v: unknown, lang: 'en' | 'ar'): unknown =>
  text(v) ? v[lang] : Array.isArray(v) ? v.map((x) => read(x, lang)) : is(v) ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, read(x, lang)])) : v;

/**
 * A record of the plan with this visitor's edit over it: only the fields a person may type. Its state, what it waits for and
 * the plan's own history stay the plan's, so an approval shows on an edited record too.
 */
function edited(entity: EntityDef | undefined, base: RecordRow, own: RecordRow): RecordRow {
  const row: Record<string, unknown> = { ...base };
  for (const f of entity?.fields ?? []) {
    if (f.readOnly || f.computed !== undefined) continue;
    if (own[f.id] === undefined) delete row[f.id];
    else row[f.id] = own[f.id];
  }
  const past = (r: RecordRow) => (Array.isArray(r.history) ? (r.history as unknown[]).filter(is) : []);
  const mine = past(own).filter((h) => String(h.at).includes('T')); // the visitor's entries have a time of day, the month's a date
  return { ...row, id: base.id, history: [...mine, ...past(base)] } as unknown as RecordRow;
}

/** What the record screens draw: the plan's records with the visitor's over them, names in the reader's language. */
export function planView(plan: PlanRecords, visit: Visit, locale: string): RecordsData {
  const rows = Object.fromEntries(Object.entries(plan.rows).map(([type, base]) => {
    const own = new Map((visit[type] ?? []).map((r) => [r.id, r]));
    const known = new Set(base.map((r) => r.id));
    const entity = plan.entities.find((e) => e.id === type);
    const now = base.map((r) => (own.has(r.id) ? edited(entity, r, own.get(r.id)!) : r));
    return [type, read([...now, ...[...own.values()].filter((r) => !known.has(r.id))], locale === 'ar' ? 'ar' : 'en')];
  })) as Rows;
  return { entities: plan.entities, workflows: plan.workflows, tools: plan.tools, rows };
}

/**
 * A list's columns for these rows. A column that says nothing is left out: empty or zero in every row, or the record's own number
 * again. The total and the status follow the first date, so that they are in view when a wide list has to be scrolled.
 */
export function listColumns(data: RecordsData, type: string, columns: ListModel['columns']): ListModel['columns'] {
  const rows = data.rows[type] ?? [];
  const idle = (id: string) => rows.every((r) => [undefined, '', '0'].includes(r[id] as string | undefined)) || rows.every((r) => r[id] === r.id);
  const kept = columns.filter((c) => c.kind === 'status' || !rows.length || !idle(c.id));
  const main = kept.filter((c) => c.kind === 'status' || c.id === 'total_amount');
  const rest = kept.filter((c) => !main.includes(c));
  const at = rest.findIndex((c) => c.kind === 'date') + 1;
  return at ? [...rest.slice(0, at), ...main, ...rest.slice(at)] : kept;
}

type Line = { table: string; item: FieldDef; quantity?: FieldDef; price?: FieldDef };
/** The parts of a type's line table, when a line names an item: the form then takes one item and a quantity. */
export function lineOf(data: Pick<RecordsData, 'entities'>, type: string): Line | undefined {
  const table = data.entities.find((e) => e.id === type)?.relations?.find((r) => r.kind === 'child_table');
  const fields = data.entities.find((e) => e.id === table?.target)?.fields ?? [];
  const item = fields.find((f) => f.type === 'link' && f.target === 'item');
  const typed = (f: FieldDef) => f.computed === undefined && !f.readOnly;
  return table && item && {
    table: table.id, item, quantity: fields.find((f) => f.type === 'decimal' && typed(f)),
    price: fields.find((f) => f.type === 'money' && typed(f)),
  };
}

/** An amount with the currency's own number of decimals; the digits are padded, never rounded. */
const full = (value: string, currency: string): Money => {
  const digits = new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits ?? 2;
  const [whole = '0', part = ''] = value.split('.');
  return { value: digits ? `${whole}.${part.padEnd(digits, '0')}` : value, currency };
};
/** The next number after `last` that no record has: the last record of a list need not have the highest number. */
const nextId = (type: string, last: string | undefined, used: ReadonlySet<string>): string => {
  const [, prefix, from] = /^(.*?)(\d+)$/.exec(last ?? '') ?? ['', `${type.split('_').map((w) => w[0]).join('').toUpperCase()}-`, '0000'];
  let digits = from!;
  do digits = String(BigInt(digits) + 1n).padStart(digits.length, '0'); while (used.has(`${prefix}${digits}`));
  return `${prefix}${digits}`;
};

/** What this store refuses beyond a cell's own rules: an amount below zero, and a code that another record has. */
export function visitRules(plan: PlanRecords, shown: ReadonlyArray<RecordRow>, entity: EntityDef, recordId?: string): StoreRules {
  const own = plan.rows[entity.id] ?? [];
  // A code that a person types (an item's): in the plan's own records it is the record's number. No two records share one.
  const code = entity.fields.find((f) => !f.readOnly && f.computed === undefined && own.length && own.every((r) => r[f.id] === r.id))?.id;
  const taken = new Set(code ? shown.filter((r) => r.id !== recordId).map((r) => String(r[code]).toLowerCase()) : []);
  return {
    refuse: (f, value) => (f.type === 'money' && value.startsWith('-') ? 'belowZero' : f.id === code && taken.has(value.toLowerCase()) ? 'taken' : undefined),
    keep: (row) => { if (code && row[code]) taken.add(String(row[code]).toLowerCase()); },
  };
}

/** One create, edit or import, kept in this tab. `by` is the plan's name for the role that did it. */
export function saveVisit(plan: PlanRecords, visit: Visit, request: SubmitRequest, locale: string, by: Loc, at: string): { visit: Visit; result: SubmitResult } {
  const refused = { visit, result: { status: 'refused' } as const };
  const { entityId: type, recordId, action, values, rows: many } = request;
  const view = planView(plan, visit, locale);
  const entity: EntityDef | undefined = view.entities.find((e) => e.id === type);
  if (!executable(action) || !['create', 'edit'].includes(action.kind) || !entity) return refused;
  const shown = view.rows[type] ?? [];
  const before = recordId ? shown.find((r) => r.id === recordId) : undefined;
  if (recordId && !before) return refused;
  const base = recordId ? [...(visit[type] ?? []), ...(plan.rows[type] ?? [])].find((r) => r.id === recordId) : undefined;
  const line = !recordId && !many ? lineOf(view, type) : undefined;
  const used = new Set(shown.map((r) => r.id));
  let last = shown.at(-1)?.id;
  const made: RecordRow[] = [];
  const rules = visitRules(plan, shown, entity, recordId);
  for (const typed of many ?? [values]) {
    const id = recordId ?? (last = nextId(type, last, used));
    const row: Record<string, unknown> = { ...base, id };
    const errors = [];
    for (const f of entity.fields) {
      const now = typed[f.id];
      if (f.readOnly && !before && shown.length && shown.every((r) => r[f.id] === r.id)) row[f.id] = id; // the plan's own code of a record is its number
      if (f.readOnly || f.computed !== undefined || f.type === 'attachment' || (now === undefined && before)) continue;
      const old = before?.[f.id];
      if (before && String((is(old) ? old.value : old) ?? '') === now) continue; // unchanged: a name keeps both its languages
      const cell = checkCell({ ...f, label: '', required: !!f.required }, now ?? '', view);
      const refusal = 'code' in cell ? cell.code : rules.refuse(f, cell.value);
      if (refusal) errors.push({ fieldId: f.id, code: refusal });
      else if ('value' in cell && cell.value) row[f.id] = f.type === 'money' ? full(cell.value, plan.currency) : cell.value;
      else delete row[f.id];
    }
    if (errors.length) return { visit, result: { status: 'invalid', errors, ...(many && { row: made.length }) } };
    if (line) {
      const item = view.rows.item?.find((r) => r.id === typed.demo_item);
      const quantity = typed.demo_qty ?? '';
      const price = item?.[line.price?.id === 'unit_cost' ? 'cost_price' : 'selling_price'] as Money | undefined;
      if (!item || !/^[1-9]\d{0,3}$/.test(quantity)) return refused;
      // The price can come from this tab's storage, which is not trusted.
      if (price && !/^\d+(\.\d+)?$/.test(price.value)) return { visit, result: { status: 'invalid', errors: [{ fieldId: 'demo_item', code: 'notNumber' }] } };
      // The line's amount stays empty, like the document's totals: the system works them out.
      row[line.table] = [{ [line.item.id]: item.id, ...(line.quantity && { [line.quantity.id]: quantity }), ...(line.price && price && { [line.price.id]: price }) }]; // an item may have no price yet
    }
    const first = view.workflows.find((w) => w.id === entity.workflow && w.entity === type)?.states.find((s) => s.kind === 'initial');
    if (!recordId && first) row.state = first.id;
    row.history = [{ at, by, event: recordId ? 'updated' : 'created' }, ...((base?.history as unknown[]) ?? [])];
    made.push(row as RecordRow);
    rules.keep(row);
  }
  const kept = visit[type] ?? []; // an edited record keeps its place among them
  const next = { ...visit, [type]: [...kept.map((r) => made.find((m) => m.id === r.id) ?? r), ...made.filter((m) => !kept.some((r) => r.id === m.id))] };
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ planDigest: plan.planDigest, rows: next }));
  } catch {
    return { visit, result: { status: 'not_kept' } };
  }
  return { visit: next, result: { status: 'saved_demo', recordId: made[0]!.id } };
}
