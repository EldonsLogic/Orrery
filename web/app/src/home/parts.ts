// WEB-011: what the parts of the start page are made of, by the record types of the plan. The table of pages
// (access/pages.ts) opens a part only for a role that may read every record type it holds.
import type { ActivityKind, ApprovalKind, HomeOverview, KpiId } from './types';

/** `awaiting_approval` is the list with its count. Of the activity each kind of event is a part of its own. */
export type HomePart = KpiId | 'today' | ActivityKind;

const APPROVAL_OF: Readonly<Record<ApprovalKind, string>> = {
  purchase_order: 'purchase_order', supplier_payment: 'payment', credit_note: 'credit_note', discount: 'sales_order', sales_order: 'sales_order',
  sales_invoice: 'sales_invoice', purchase_invoice: 'purchase_invoice', payment_in: 'payment', payment_out: 'payment',
};
/** Whatever may wait for a decision. The count, and an event that names no type, may be about any of them. */
export const WAITING_RECORDS: ReadonlyArray<string> = [...new Set(Object.values(APPROVAL_OF))];

/** The practice company's figures come in one answer, these parts together. */
const PRACTICE: ReadonlyArray<HomePart> = ['sales_month', 'receivables', 'cash', 'awaiting_approval'];
/** So they are asked for only by whoever may read all of them: a closed figure is not requested. */
export const practiceOpen = (open: ReadonlyArray<HomePart>): boolean => PRACTICE.every((p) => open.includes(p));

/** Is there nothing to draw? What waits and the day only stand beside figures or events, so they do not count on their own. */
export const nothingIn = (o: HomeOverview): boolean => !o.practice && !o.cash && o.kpis.length === 0 && o.activity.length === 0;

/** The overview with the open parts alone. A figure, an approval or an event of a kind that is not known here is left out: nobody can say which right it needs. */
export const shownTo = (open: ReadonlyArray<HomePart>, o: HomeOverview): HomeOverview => {
  const has = (p: HomePart) => open.includes(p);
  return {
    ...o,
    today: has('today') ? o.today : null,
    kpis: o.kpis.filter((k) => has(k.id)),
    cash: has('cash') ? o.cash : undefined,
    approvals: has('awaiting_approval') ? o.approvals.filter((a) => Object.hasOwn(APPROVAL_OF, a.kind)) : [],
    activity: o.activity.filter((a) => has(a.kind)),
    waitingClosed: !has('awaiting_approval'),
  };
};
