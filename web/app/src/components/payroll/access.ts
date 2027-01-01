// WEB-047: who sees what. One place removes salary figures, so a view that receives redacted data cannot show them.
// Screen-level only: the real service must not send these fields to a caller without salary access.
import { payrollRoles, type Run } from './fixture';

export type PayrollAccess = { view: boolean; salaries: boolean; approve: boolean };

/** `opens` asks the table of pages (access/pages.ts): who opens the runs, and who opens the exports and with them sees salaries. To approve is an action and stays a right of its own. */
export function accessFor(opens: (address: string) => boolean, roleIds: readonly string[]): PayrollAccess {
  const view = opens('/payroll/');
  const salaries = view && opens('/payroll/exports/');
  return { view, salaries, approve: salaries && payrollRoles.approve.some((r) => roleIds.includes(r)) };
}

/** The run as this caller may see it: without salary access no amount, total or per-person issue is carried. */
export function runFor(run: Run, access: PayrollAccess): Run {
  if (access.salaries) return run;
  return { ...run, totals: undefined, issues: [], lines: run.lines.map(({ employeeId }) => ({ employeeId })) };
}

/** Export files carry salaries: only an approved run of that market feeds one. The newest period wins. */
export const exportRun = (runs: readonly Run[], market: Run['market']): Run | undefined =>
  runs.filter((r) => r.market === market && r.status === 'approved').sort((a, b) => b.period.localeCompare(a.period))[0];
