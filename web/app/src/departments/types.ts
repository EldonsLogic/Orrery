// View model for the department home screens (WEB-025): sales, purchasing, inventory and warehouse, accounting and finance.
// Figures and counts arrive already computed (money as a decimal string); this code never computes one. Labels are
// message keys under `departments`, so every string goes through i18n and a figure from the metrics layer needs a key.
export type DepartmentId = 'sales' | 'purchasing' | 'inventory' | 'accounting';

export type HomeFigure = {
  metric_id: string; // metrics layer id, for example "sales.revenue"
  label_key: string; // "metrics.sales.revenue": path under `departments`
  unit: 'money' | 'count';
  currency: string | null;
  value: string | number; // money stays a string
  basis: { period: string } | { as_of: string };
};

/** A queue of records that need someone: count and the record list it opens. */
export type AttentionItem = { key: string; entity: string; count: number };
export type QuickAction = { key: string; entity: string };
export type RecentRecord = { entity: string; id: string; title: string; state: string; state_key: string };

export type DepartmentHome = {
  id: DepartmentId;
  visibleToRoles: ReadonlyArray<string>;
  figures: ReadonlyArray<HomeFigure>;
  attention: ReadonlyArray<AttentionItem>;
  quick: ReadonlyArray<QuickAction>;
  recent: ReadonlyArray<RecentRecord>;
};

export type HomeAnswer = { ok: true; home: DepartmentHome } | { ok: false; code: 'DEP-001' | 'DEP-002' | 'DEP-003' | 'bad_request' | 'rate_limited' | 'denied' | 'other' | 'network'; retryAfter?: number };

/** The only way the screens reach a department home. Sample data or HTTP (httpPort.ts). */
export interface DepartmentsPort {
  list(): Promise<ReadonlyArray<DepartmentId>>;
  home(id: DepartmentId): Promise<HomeAnswer>;
}
