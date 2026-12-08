// Synthetic data (invented company, round numbers) shaped like ReportBuilder.run output. A fake port only; no network.
import type { PeriodOption, ReportDefinition, ReportParams, ReportResult, ReportsPort, ResultRow, RunAnswer } from '../types';

export const fixturePeriods: ReadonlyArray<PeriodOption> = [
  { period: '2026-11', as_of: '2026-11-30' },
  { period: '2026-10', as_of: '2026-10-31' },
];
export const fixtureCurrency = 'SAR';

export const fixtureDefinitions: ReadonlyArray<ReportDefinition> = [
  {
    id: 'monthly_sales', kind: 'report', labels: { ar: 'تقرير المبيعات الشهري', en: 'Monthly sales report' },
    metrics: [{ ref: 'sales.revenue', display: 'table' }, { ref: 'sales.order_count', display: 'table' }, { ref: 'finance.receivables_outstanding', display: 'table' }],
    visibleToRoles: ['owner', 'accountant'],
  },
  {
    id: 'owner_dashboard', kind: 'dashboard', labels: { ar: 'لوحة المالك', en: 'Owner dashboard' },
    metrics: [{ ref: 'sales.revenue', display: 'kpi' }, { ref: 'sales.order_count', display: 'kpi' }, { ref: 'finance.receivables_outstanding', display: 'kpi' }],
    visibleToRoles: ['owner'],
  },
];

type Fig = { sales: string; orders: number; recv: string; mark: number };
const FIGURES: Record<string, Fig> = {
  '2026-11': { sales: '184250.50', orders: 42, recv: '61300.00', mark: 318 },
  '2026-10': { sales: '1204000.00', orders: 37, recv: '55120.75', mark: 271 },
};
const META: Record<string, { label_key: string; unit: 'money' | 'count'; grain: 'period' | 'as_of' }> = {
  'sales.revenue': { label_key: 'metrics.sales.revenue', unit: 'money', grain: 'period' },
  'sales.order_count': { label_key: 'metrics.sales.order_count', unit: 'count', grain: 'period' },
  'finance.receivables_outstanding': { label_key: 'metrics.finance.receivables_outstanding', unit: 'money', grain: 'as_of' },
};

function row(ref: string, display: ResultRow['display'], p: ReportParams, f: Fig): ResultRow {
  const m = META[ref];
  const value = ref === 'sales.revenue' ? f.sales : ref === 'sales.order_count' ? f.orders : f.recv;
  return {
    metric_id: ref, label_key: m.label_key, unit: m.unit, display,
    params: m.grain === 'period' ? { period: p.period, ...(m.unit === 'money' ? { currency: p.currency } : {}) } : { as_of: p.as_of, currency: p.currency },
    currency: m.unit === 'money' ? p.currency : null, value, watermark: f.mark,
  };
}

/** A fake port. `roles` stands for the caller's roles; the real port answers from the builder's role check. */
export function fakePort(roles: ReadonlyArray<string> = ['owner'], overrides: Partial<Record<string, RunAnswer>> = {}): ReportsPort & { calls: Array<[string, ReportParams]> } {
  const calls: Array<[string, ReportParams]> = [];
  const visible = (d: ReportDefinition) => d.visibleToRoles.some((r) => roles.includes(r));
  return {
    calls,
    list: async () => fixtureDefinitions.filter(visible),
    run: async (id, params) => {
      calls.push([id, params]);
      if (overrides[id]) return overrides[id]!;
      const d = fixtureDefinitions.find((x) => x.id === id);
      if (!d || !visible(d)) return { ok: false, code: 'RPT-005' };
      const f = FIGURES[params.period];
      if (!f) return { ok: false, code: 'RPT-007' };
      const result: ReportResult = { report_id: d.id, labels: d.labels, rows: d.metrics.map((m) => row(m.ref, m.display ?? 'table', params, f)) };
      return { ok: true, result };
    },
  };
}

/** Untrusted label text that tries to become markup or a message placeholder. Must render as plain text. */
export const INJECTION = '<img src=x onerror="alert(1)"> {rate} <script>alert(2)</script>';
