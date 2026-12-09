// Synthetic data (invented company, round numbers) shaped like metrics-layer answers. A fake port only; no network.
import type { DepartmentHome, DepartmentId, DepartmentsPort, HomeAnswer } from '../types';

export const fixtureCurrency = 'SAR';
const P = { period: '2026-11' };
const A = { as_of: '2026-11-30' };

export const fixtureHomes: ReadonlyArray<DepartmentHome> = [
  {
    id: 'sales', visibleToRoles: ['owner', 'sales_rep', 'accountant'],
    figures: [
      { metric_id: 'sales.revenue', label_key: 'metrics.sales.revenue', unit: 'money', currency: fixtureCurrency, value: '184250.50', basis: P },
      { metric_id: 'sales.order_count', label_key: 'metrics.sales.order_count', unit: 'count', currency: null, value: 42, basis: P },
      { metric_id: 'sales.open_quotes', label_key: 'metrics.sales.open_quotes', unit: 'count', currency: null, value: 9, basis: A },
    ],
    attention: [{ key: 'orders_to_approve', entity: 'sales_order', count: 3 }, { key: 'orders_to_deliver', entity: 'sales_order', count: 5 }, { key: 'invoices_overdue', entity: 'sales_invoice', count: 2 }],
    quick: [{ key: 'new_sales_order', entity: 'sales_order' }, { key: 'new_customer', entity: 'customer' }],
    recent: [
      { entity: 'sales_order', id: 'SO-0042', title: 'SO-0042', state: 'pending_approval', state_key: 'pending_approval' },
      { entity: 'sales_order', id: 'SO-0041', title: 'SO-0041', state: 'delivered', state_key: 'delivered' },
    ],
  },
  {
    id: 'purchasing', visibleToRoles: ['owner', 'accountant', 'warehouse_keeper'],
    figures: [
      { metric_id: 'purchasing.spend', label_key: 'metrics.purchasing.spend', unit: 'money', currency: fixtureCurrency, value: '96400.00', basis: P },
      { metric_id: 'purchasing.open_orders', label_key: 'metrics.purchasing.open_orders', unit: 'count', currency: null, value: 11, basis: A },
      { metric_id: 'finance.payables_outstanding', label_key: 'metrics.finance.payables_outstanding', unit: 'money', currency: fixtureCurrency, value: '42780.25', basis: A },
    ],
    attention: [{ key: 'pos_to_approve', entity: 'purchase_order', count: 2 }, { key: 'receipts_pending', entity: 'purchase_order', count: 6 }],
    quick: [{ key: 'new_purchase_order', entity: 'purchase_order' }],
    recent: [{ entity: 'purchase_order', id: 'PO-0107', title: 'PO-0107', state: 'ordered', state_key: 'ordered' }],
  },
  {
    id: 'inventory', visibleToRoles: ['owner', 'warehouse_keeper'],
    figures: [
      { metric_id: 'inventory.stock_value', label_key: 'metrics.inventory.stock_value', unit: 'money', currency: fixtureCurrency, value: '318900.00', basis: A },
      { metric_id: 'inventory.low_stock_items', label_key: 'metrics.inventory.low_stock_items', unit: 'count', currency: null, value: 7, basis: A },
    ],
    attention: [{ key: 'items_low', entity: 'item', count: 7 }, { key: 'transfers_open', entity: 'stock_transfer', count: 1 }],
    quick: [{ key: 'new_item', entity: 'item' }, { key: 'new_stock_transfer', entity: 'stock_transfer' }],
    recent: [{ entity: 'stock_transfer', id: 'ST-0019', title: 'ST-0019', state: 'in_transit', state_key: 'in_transit' }],
  },
  {
    id: 'accounting', visibleToRoles: ['owner', 'accountant'],
    figures: [
      { metric_id: 'finance.receivables_outstanding', label_key: 'metrics.finance.receivables_outstanding', unit: 'money', currency: fixtureCurrency, value: '61300.00', basis: A },
      { metric_id: 'finance.payables_outstanding', label_key: 'metrics.finance.payables_outstanding', unit: 'money', currency: fixtureCurrency, value: '42780.25', basis: A },
      { metric_id: 'finance.cash_position', label_key: 'metrics.finance.cash_position', unit: 'money', currency: fixtureCurrency, value: '127450.75', basis: A },
    ],
    attention: [{ key: 'invoices_draft', entity: 'sales_invoice', count: 4 }, { key: 'payments_unmatched', entity: 'payment', count: 0 }],
    quick: [{ key: 'new_invoice', entity: 'sales_invoice' }, { key: 'new_payment', entity: 'payment' }],
    recent: [{ entity: 'sales_invoice', id: 'INV-0310', title: 'INV-0310', state: 'draft', state_key: 'draft' }],
  },
];

/** A fake port. `roles` stands for the caller's roles; the real port answers from the role check of the metrics layer. */
export function fakePort(roles: ReadonlyArray<string> = ['owner'], overrides: Partial<Record<DepartmentId, HomeAnswer>> = {}): DepartmentsPort & { calls: DepartmentId[] } {
  const calls: DepartmentId[] = [];
  const visible = (h: DepartmentHome) => h.visibleToRoles.some((r) => roles.includes(r));
  return {
    calls,
    list: async () => fixtureHomes.filter(visible).map((h) => h.id),
    home: async (id) => {
      calls.push(id);
      if (overrides[id]) return overrides[id]!;
      const h = fixtureHomes.find((x) => x.id === id);
      if (!h || !visible(h)) return { ok: false, code: 'DEP-001' };
      return { ok: true, home: h };
    },
  };
}

export const INJECTION = '<img src=x onerror=alert(1)>';
