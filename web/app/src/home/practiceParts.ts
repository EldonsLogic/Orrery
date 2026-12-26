// WEB-062: the parts of the figures that sit beside what the pages already read: tables, what waits beside a figure, the
// bank and the cash box, and the reports the plan has no figures for. An older stored answer has none of them (absent:
// the page draws as before). A part that is there is checked whole: one bad cell refuses the part, and the page says so.
import { CURRENCY, DAY, isMatch, isObject, isText, METRIC } from '../lib/liveData';
import { AMOUNT, isCount, isLocal } from './practice';
import type { LocalText } from './types';

/** undefined: the answer has no such part. 'broken': it has one that cannot be read. */
export type Read<T> = T | 'broken' | undefined;

/** Every column the pages have a heading for, with the one unit it comes in. */
const COLUMNS = {
  warehouse: 'name', item: 'name', customer: 'name', supplier: 'name', branch: 'name', what: 'name', party: 'name',
  document: 'text', day: 'day', due: 'day', state: 'state',
  on_hand: 'count', to_deliver: 'count', arriving: 'count', reorder_level: 'count', days_left: 'count', days_late: 'count',
  'left': 'number', // the server's column name; quoted because the style check takes a bare one for a CSS offset
  value: 'money', sales: 'money', waiting: 'money', amount: 'money', owed: 'money', late: 'money', in: 'money', out: 'money', balance: 'money',
} as const;
/** The columns where a row may have nothing to say; anywhere else an empty cell cannot be read. */
const MAY_BE_EMPTY: ReadonlySet<ColumnId> = new Set(['in', 'out', 'sales', 'waiting', 'late', 'due', 'days_left', 'days_late', 'document', 'party']);
export const TABLE_IDS = ['low_stock', 'by_warehouse', 'by_customer', 'by_branch', 'by_supplier', 'by_invoice', 'orders', 'money_moves'] as const;
/** How far a document is: the states of services/studio/practice/progress.py, whose words are `practiceHome.states`. */
const STATES = ['waiting', 'no_approval', 'approved', 'part_delivered', 'delivered', 'part_received', 'received', 'part_invoiced', 'invoiced', 'submitted', 'recorded', 'part_paid', 'paid'];

export type ColumnId = keyof typeof COLUMNS;
export type Cell = string | number | null;
export type PracticeTable = {
  id: (typeof TABLE_IDS)[number];
  columns: ReadonlyArray<{ id: ColumnId; unit: (typeof COLUMNS)[ColumnId] }>;
  rows: ReadonlyArray<ReadonlyArray<Cell>>;
  madeUp?: boolean;
  /** Stock only: kind of move -> it runs without a person. */
  alone?: Readonly<Record<string, boolean>>;
};
export type Names = Readonly<Record<string, LocalText>>;
export type Tables = { tables: ReadonlyArray<PracticeTable>; names: Names };

const isCell: Record<string, (v: unknown, names: Names) => boolean> = {
  name: (v, names) => typeof v === 'string' && Object.hasOwn(names, v),
  text: (v) => isText(v, 64),
  day: (v) => isMatch(v, DAY),
  state: (v) => STATES.includes(v as string),
  count: isCount,
  number: (v) => Number.isSafeInteger(v), // may be below zero: more is promised than there is
  money: (v) => isMatch(v, AMOUNT),
};

function isTable(t: unknown, names: Names): t is PracticeTable {
  if (!isObject(t) || !(TABLE_IDS as ReadonlyArray<unknown>).includes(t.id)) return false;
  const { columns, rows, madeUp, alone } = t;
  if (madeUp !== undefined && typeof madeUp !== 'boolean') return false;
  if (alone !== undefined && !(isObject(alone) && Object.values(alone).every((a) => typeof a === 'boolean'))) return false;
  if (!Array.isArray(columns) || !columns.length || !Array.isArray(rows) || !rows.length || rows.length > 5000) return false;
  const known = columns.every((c) => isObject(c) && Object.hasOwn(COLUMNS, c.id as string) && COLUMNS[c.id as ColumnId] === c.unit);
  if (!known || new Set(columns.map((c) => (c as { id: string }).id)).size !== columns.length) return false;
  const cols = columns as PracticeTable['columns'];
  return rows.every((r) => Array.isArray(r) && r.length === cols.length && r.every((v, n) => (v === null ? MAY_BE_EMPTY.has(cols[n]!.id) : isCell[cols[n]!.unit]!(v, names))));
}

/** A map the answer keeps by report or department id; `of` reads the entry of one. */
function entry<T>(part: unknown, id: string, of: (found: unknown) => T | 'broken'): Read<T> {
  if (part === undefined) return undefined;
  if (!isObject(part)) return 'broken';
  return Object.hasOwn(part, id) ? of(part[id]) : undefined;
}

export const tablesOf = (part: unknown, id: string, names: unknown): Read<Tables> =>
  entry<Tables>(part, id, (found) => {
    const known = isObject(names) && Object.values(names).every(isLocal) ? (names as Names) : {};
    return Array.isArray(found) && found.every((t) => isTable(t, known)) ? { tables: found as PracticeTable[], names: known } : 'broken';
  });

/** Metric id -> the amount that waits for a person beside that figure. */
export const waitingOf = (part: unknown, id: string): Read<Readonly<Record<string, string>>> =>
  entry<Record<string, string>>(part, id, (found) =>
    isObject(found) && Object.entries(found).every(([k, v]) => METRIC.test(k) && isMatch(v, AMOUNT)) ? (found as Record<string, string>) : 'broken',
  );

export function withoutOf(part: unknown): Read<ReadonlyArray<LocalText>> {
  if (part === undefined) return undefined;
  return Array.isArray(part) && part.every(isLocal) ? part : 'broken';
}

/** How many invoices are past their due date. */
export const overdueOf = (part: unknown): Read<number> => (part === undefined ? undefined : isCount(part) ? part : 'broken');

/** What customers owe once nothing waits, as a sum: `sum` less the payments that wait is `rest`. */
export type Owed = { sum: string; less: string; rest: string };
export const isOwed = (v: unknown): v is Owed => isObject(v) && [v.sum, v.less, v.rest].every((x) => isMatch(x, AMOUNT));
export const owedOf = (part: unknown): Read<Owed> => (part === undefined ? undefined : isOwed(part) ? part : 'broken');

type Exact = { amount: string; currency: string };
export type Cash = { value: Exact; bank: Exact; cash: Exact; waiting?: { in?: Exact; out?: Exact }; madeUp?: boolean };

const isExact = (v: unknown) => isObject(v) && isMatch(v.amount, AMOUNT) && isMatch(v.currency, CURRENCY);

export function cashOf(part: unknown): Read<Cash> {
  if (part === undefined) return undefined;
  if (!isObject(part) || ![part.value, part.bank, part.cash].every(isExact)) return 'broken';
  const { waiting: w, madeUp } = part;
  if (w !== undefined && !(isObject(w) && [w.in, w.out].every((side) => side === undefined || isExact(side)))) return 'broken';
  if (madeUp !== undefined && typeof madeUp !== 'boolean') return 'broken';
  return part as unknown as Cash;
}
