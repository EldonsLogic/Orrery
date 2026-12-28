// View model for the reports and dashboard screens (WEB-006). Shapes mirror the OPR-008 report builder
// (services/operate/reports/builder.py): a Blueprint `report` definition and the result of `ReportBuilder.run`.
// Figures arrive already computed (money as a decimal string, counts as integers); this code never computes one.

export type Loc = { ar: string; en: string };
export type Display = 'table' | 'kpi' | 'line' | 'bar' | 'pie';

export type ReportDefinition = {
  id: string;
  kind: 'report' | 'dashboard';
  labels: Loc; // from the drafting model: untrusted text, rendered as plain text only
  metrics: ReadonlyArray<{ ref: string; display?: Display }>;
  visibleToRoles: ReadonlyArray<string>;
};

export type ReportParams = { period: string; as_of: string; currency: string };

export type ResultRow = {
  metric_id: string;
  label_key: string; // "metrics.sales.revenue": message path under `reports`
  unit: 'money' | 'count';
  display: Display;
  params: Record<string, string>;
  currency: string | null;
  value: string | number; // money stays a string
  watermark: number;
};

/** `branch`: the name of the one branch the figures are limited to (contract 0.3.0); without it they cover the company. */
export type ReportResult = { report_id: string; labels: Loc; rows: ReadonlyArray<ResultRow>; branch?: Loc };

/** Refusal codes of the builder (errors.py). Shown as plain sentences by code; the code itself stays internal. */
export type ReportCode = 'RPT-001' | 'RPT-002' | 'RPT-003' | 'RPT-004' | 'RPT-005' | 'RPT-007';
export type RunAnswer = { ok: true; result: ReportResult } | { ok: false; code: string; retryAfter?: number };

export type PeriodOption = { period: string; as_of: string };

/** The only way the screens reach figures. The live adapter is httpPort.ts; no engine call happens here. */
export interface ReportsPort {
  /** `onCut` is called when the caller may see more reports than the list holds. */
  list(onCut?: () => void): Promise<ReadonlyArray<ReportDefinition>>;
  run(reportId: string, params: ReportParams): Promise<RunAnswer>;
}
