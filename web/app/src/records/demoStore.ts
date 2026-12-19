// WEB-062: the local demo's records. Sample data only, kept in this tab's sessionStorage, one set per workspace.
// Off in a default build. Amounts are computed here in whole halalas; tax is left to the tax service (no VAT or
// grand total on a demo order).
import { fixtureCurrency } from '../reports/fixture';
import { fixtureData } from './fixture/rows';
import type { Money, RecordRow, RecordsData } from './types';

export const demoStoreEnabled = () => process.env.NEXT_PUBLIC_DEMO_STORE === '1' || !!process.env.NEXT_PUBLIC_SERVICES_URL;

const ENTITIES = new Set(['customer', 'sales_order']);
export const demoEntity = (entityId: string) => demoStoreEnabled() && ENTITIES.has(entityId);

/** Pages are built ahead (static export), so each entity has a fixed number of ids for new records. */
const SLOTS = 20;
export function demoIds(entityId: string): string[] {
  const rows = fixtureData.rows[entityId] ?? [];
  const m = /^(.*?)(\d+)$/.exec(rows.at(-1)?.id ?? '');
  if (!ENTITIES.has(entityId) || !m) return [];
  return Array.from({ length: SLOTS }, (_, i) => `${m[1]}${String(Number(m[2]) + i + 1).padStart(m[2]!.length, '0')}`);
}

type Saved = Record<string, Record<string, RecordRow>>; // entity -> record id -> whole row
const keyOf = (scope: string) => `seshna.demo.v1.${scope}`;
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
/** What storage holds is not trusted: anything that is not a row kept under its own id is dropped. */
function read(scope: string): Saved {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(keyOf(scope)) ?? '{}');
    if (!isObject(parsed)) return {};
    return Object.fromEntries(
      Object.entries(parsed).filter(([entity, byId]) => ENTITIES.has(entity) && isObject(byId)).map(([entity, byId]) =>
        [entity, Object.fromEntries(Object.entries(byId as object).filter(([id, row]) => isObject(row) && row.id === id))]),
    ) as Saved;
  } catch {
    return {};
  }
}
const AMOUNT = /^\d{1,12}(\.\d{1,2})?$/;

/** The fixture with this tab's created and edited records over it. */
export function demoData(base: RecordsData, scope: string): RecordsData {
  const saved = read(scope);
  const rows = { ...base.rows };
  for (const [entity, byId] of Object.entries(saved)) {
    const old = base.rows[entity] ?? [];
    const added = Object.values(byId).filter((r) => !old.some((o) => o.id === r.id));
    rows[entity] = [...old.map((o) => byId[o.id] ?? o), ...added.sort((a, b) => a.id.localeCompare(b.id))];
  }
  return { ...base, rows };
}

const cents = (value: string) => {
  const [whole = '0', part = ''] = value.split('.');
  return Number(whole) * 100 + Number(part.padEnd(2, '0').slice(0, 2));
};
const fromCents = (n: number) => `${Math.floor(n / 100)}.${String(n % 100).padStart(2, '0')}`;
const money = (value: string): Money => ({ value, currency: fixtureCurrency });

/** Create (no recordId) or edit. Returns the record id, or null when the input cannot be saved. */
export function demoSave(scope: string, entityId: string, recordId: string | undefined, values: Readonly<Record<string, string>>): string | null {
  const entity = fixtureData.entities.find((e) => e.id === entityId);
  if (!entity || !demoEntity(entityId)) return null;
  const rows = demoData(fixtureData, scope).rows[entityId] ?? [];
  const old = recordId ? rows.find((r) => r.id === recordId) : undefined;
  const id = recordId ? old?.id : demoIds(entityId).find((x) => !rows.some((r) => r.id === x));
  if (!id) return null;
  const row: Record<string, unknown> = { ...(old ?? {}), id };
  for (const f of entity.fields) {
    const v = values[f.id];
    if (f.readOnly || f.computed !== undefined || v === undefined) continue; // computed values are never typed
    if (f.required && !v.trim()) return null;
    if (f.type === 'money' && v && !AMOUNT.test(v)) return null;
    if (f.type === 'money') row[f.id] = v ? money(v) : undefined;
    else row[f.id] = v;
  }
  if (!old && entity.fields.some((f) => f.required && !row[f.id])) return null;
  if (!old && entityId === 'sales_order') {
    const price = fixtureData.rows.item?.find((r) => r.id === values.demo_item)?.selling_price as Money | undefined;
    if (!price || !/^[1-9]\d{0,3}$/.test(values.demo_qty ?? '')) return null;
    const amount = money(fromCents(cents(price.value) * Number(values.demo_qty)));
    row.state = 'draft';
    row.items = [{ item: values.demo_item, qty: values.demo_qty, rate: price, amount }];
    row.subtotal = amount;
  }
  const saved = read(scope);
  try {
    sessionStorage.setItem(keyOf(scope), JSON.stringify({ ...saved, [entityId]: { ...saved[entityId], [id]: row } }));
  } catch {
    return null;
  }
  return id;
}

/** New orders made in this tab: how many in all, and those dated in `period` (YYYY-MM) with their value before tax. */
export function draftOrders(scope: string, period: string): { total: number; count: number; value: string } {
  const rows = Object.values(read(scope).sales_order ?? {}).filter((r) => !fixtureData.rows.sales_order!.some((o) => o.id === r.id));
  const priced = rows.flatMap((r) => {
    const v = (r.subtotal as Money | undefined)?.value;
    return typeof v === 'string' && AMOUNT.test(v) ? [{ date: String(r.order_date), cents: cents(v) }] : [];
  });
  const inPeriod = priced.filter((r) => r.date.startsWith(`${period}-`));
  return { total: priced.length, count: inPeriod.length, value: fromCents(inPeriod.reduce((sum, r) => sum + r.cents, 0)) };
}
