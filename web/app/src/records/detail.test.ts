// WEB-029: the record detail view models (line items, totals, history) and digit grouping. Pure.
import { describe, expect, it } from 'vitest';
import { fixtureData as D } from './fixture/rows';
import { buildFormModel } from './formModel';
import { buildActivity, buildLines, groupDigits, linkedName, splitTotals } from './detailModel';

const owner = { roleIds: ['owner'] };
const keeper = { roleIds: ['warehouse_keeper'] };
const nobody = { roleIds: ['guest'] };

describe('groupDigits', () => {
  it('groups the integer part and keeps the decimals exactly as given', () => {
    expect(groupDigits('1150.00')).toBe('1,150.00');
    expect(groupDigits('70380.00')).toBe('70,380.00');
    expect(groupDigits('1234567.5')).toBe('1,234,567.5');
    expect(groupDigits('-61200.00')).toBe('-61,200.00');
    expect(groupDigits('999')).toBe('999');
  });
  it('leaves anything that is not a plain decimal untouched', () => {
    expect(groupDigits('')).toBe('');
    expect(groupDigits('12a34')).toBe('12a34');
    expect(groupDigits('1e9')).toBe('1e9');
  });
});

describe('buildLines', () => {
  it('reads a child table from the parent record with Blueprint labels and linked names', () => {
    const [items] = buildLines(D, 'sales_order', owner, 'en', 'SO-00001');
    expect(items?.title).toBe('Items');
    expect(items?.columns.map((c) => c.label)).toEqual(['Item', 'Quantity', 'Rate', 'Amount']);
    expect(items?.columns.map((c) => c.numeric)).toEqual([false, true, true, true]);
    expect(items?.rows).toHaveLength(2);
    const first = items!.rows[0]!.cells;
    expect(first[0]).toMatchObject({ kind: 'link', text: 'Rice 5 kg', href: '/records/item/ITM-001/' });
    expect(first[3]).toMatchObject({ kind: 'money', money: { value: '490.00', currency: 'SAR' } });
  });
  it('uses the reader language', () => {
    expect(buildLines(D, 'sales_order', owner, 'ar', 'SO-00001')[0]?.columns[0]?.label).toBe('الصنف');
  });
  it('is empty for entities without a child table, a new record, or a caller who cannot open the record', () => {
    expect(buildLines(D, 'customer', owner, 'en', 'CUST-001')).toEqual([]);
    expect(buildLines(D, 'sales_order', owner, 'en')).toEqual([]);
    expect(buildLines(D, 'sales_order', nobody, 'en', 'SO-00001')).toEqual([]);
  });
  it('shows the linked id, not its name, when the caller cannot open the linked entity', () => {
    const accountant = { roleIds: ['accountant'] };
    const cell = buildLines(D, 'sales_order', accountant, 'en', 'SO-00001')[0]!.rows[0]!.cells[0]!;
    expect(cell.text).toBe('ITM-001');
    expect(cell.href).toBeUndefined();
  });
});

describe('splitTotals', () => {
  it('moves the read-only money fields of a document into the totals block, the last one as the grand total', () => {
    const model = buildFormModel(D, 'sales_order', owner, 'en', 'SO-00001')!;
    const { fields, totals } = splitTotals(D, model);
    expect(totals.map((x) => x.label)).toEqual(['Subtotal', 'VAT', 'Total']);
    expect(totals.map((x) => x.grand)).toEqual([false, false, true]);
    expect(totals[2]).toMatchObject({ value: '1150.00', currency: 'SAR' });
    expect(fields.map((f) => f.id)).toEqual(['customer', 'order_date']);
  });
  it('keeps master records whole', () => {
    const model = buildFormModel(D, 'customer', owner, 'en', 'CUST-001')!;
    expect(splitTotals(D, model).totals).toEqual([]);
  });
});

describe('buildActivity', () => {
  it('lists the history newest first with workflow state labels and tones', () => {
    const a = buildActivity(D, 'sales_order', keeper, 'ar', 'SO-00004');
    expect(a.map((x) => x.event)).toEqual(['state', 'state', 'created']);
    expect(a[0]).toMatchObject({ stateLabel: 'تم التسليم', tone: 'success', by: 'Omar Nasser', at: '2026-03-05T14:45:00Z' });
  });
  it('says that a record needed no approval, which is no step somebody moved it to', () => {
    const rows = D.rows.sales_order!.map((r) => (r.id === 'SO-00004' ? { ...r, history: [{ at: '2026-03-04', by: 'Sample', event: 'state' as const, to: 'no_approval' }] } : r));
    const [line] = buildActivity({ ...D, rows: { ...D.rows, sales_order: rows } }, 'sales_order', keeper, 'en', 'SO-00004');
    expect(line).toEqual({ key: '2026-03-04-0', at: '2026-03-04', by: 'Sample', event: 'noApproval' });
  });
  it('names the document whose approval moved a record on, and any other step as it was', () => {
    const step = (more: object) => {
      const rows = D.rows.sales_order!.map((r) => (r.id === 'SO-00004' ? { ...r, history: [{ at: '2026-03-04', by: 'You', event: 'state' as const, to: 'delivered', ...more }] } : r));
      return buildActivity({ ...D, rows: { ...D.rows, sales_order: rows } }, 'sales_order', keeper, 'en', 'SO-00004')[0]!;
    };
    expect(step({ approved: 'invoice' })).toEqual({ key: '2026-03-04-0', at: '2026-03-04', by: 'You', event: 'approvedInvoice' });
    expect(step({ approved: 'payment' })).toEqual({ key: '2026-03-04-0', at: '2026-03-04', by: 'You', event: 'approvedPayment' });
    for (const more of [{}, { approved: 'order' }, { approved: 'toString' }]) expect(step(more)).toMatchObject({ event: 'state', stateLabel: 'Delivered' });
  });
  it('is empty for a caller who cannot open the record and for a new record', () => {
    expect(buildActivity(D, 'sales_order', nobody, 'en', 'SO-00001')).toEqual([]);
    expect(buildActivity(D, 'sales_order', owner, 'en')).toEqual([]);
  });
});

describe('record links are encoded (WEB-029 review)', () => {
  const odd = {
    ...D,
    rows: {
      ...D.rows,
      sales_order: D.rows.sales_order!.map((r) =>
        r.id === 'SO-00001' ? { ...r, items: [{ item: '../x?a', qty: '1', rate: { value: '1.00', currency: 'SAR' }, amount: { value: '1.00', currency: 'SAR' } }] } : r),
    },
  };
  it('puts a value with a slash or a question mark into the link path encoded', () => {
    const [items] = buildLines(odd, 'sales_order', owner, 'en', 'SO-00001');
    expect(items!.rows[0]!.cells[0]!.href).toBe('/records/item/..%2Fx%3Fa/');
  });
});

describe('linkedName (a link shows the target name only when the caller may see that field)', () => {
  const hideName = (data: typeof D, role: string) => ({
    ...data,
    tools: data.tools.map((t) =>
      t.name === 'customer.get' ? { ...t, field_access: { hidden_by_role: { [role]: ['customer_name'] }, read_only_by_role: {} } } : t),
  });
  it('shows the name to a caller who may open the target and see the name', () => {
    expect(linkedName(D, 'customer', 'CUST-001', owner)).toBeTruthy();
  });
  it('falls back to nothing (the number is shown) when the name field is hidden for the caller or the caller may not open the target', () => {
    expect(linkedName(hideName(D, 'owner'), 'customer', 'CUST-001', owner)).toBeUndefined();
    expect(linkedName(D, 'customer', 'CUST-001', nobody)).toBeUndefined();
  });
});
