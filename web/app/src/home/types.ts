// Owner home view-model (WEB-029). Numbers come from code (the metrics layer later), words from i18n.
import type { Locale } from '../i18n';
import type { Cash, Owed, Read } from './practiceParts';

export type LocalText = Readonly<Record<Locale, string>>;
/** `amount` as text is an exact decimal and is shown as given; a number is shown with its currency's decimals. */
export type Money = { amount: number | string; currency: string };

export type KpiId = 'sales_month' | 'receivables' | 'awaiting_approval' | 'cash';
export type Kpi = {
  id: KpiId;
  value: Money | { count: number };
  /** WEB-062: what is not in the value yet because a person has not decided. */
  waiting?: Money;
  /** Signed percent against last month; the word (up, down) comes from i18n, never colour alone. */
  change?: number;
  /** Items that need attention, shown with the warning icon and a word. */
  overdue?: Read<number>;
  /** WEB-062: how this figure and the payments that wait come together in the end. */
  after?: Read<Owed>;
  /** Days the oldest item has waited. */
  oldestDays?: number;
  /** Month-end values for the last six months, oldest first; drawn as a sparkline only where a trend earns its place. */
  trend?: ReadonlyArray<number>;
};

export type ApprovalKind =
  | 'purchase_order' | 'supplier_payment' | 'credit_note' | 'discount'
  | 'sales_order' | 'sales_invoice' | 'purchase_invoice' | 'payment_in' | 'payment_out';
/** Drafted by Seshna, waiting for a person: nothing posts until someone approves. */
/** A kind the screen does not know is shown as a plain waiting item. */
export type Approval = { id: string; kind: ApprovalKind | (string & {}); ref: string; party: LocalText; amount: Money; reason: LocalText };

export type ActivityKind = 'invoice_paid' | 'approved' | 'drafted' | 'stock_low' | 'order_created';
export type Activity = {
  id: string;
  kind: ActivityKind;
  /** ISO time in UTC. */
  at: string;
  ref?: string;
  party?: LocalText;
  amount?: Money;
  count?: number;
};

export type TodayFacts = { deliveries: number; collections: Money & { count: number }; payments: Money & { count: number } };

/** WEB-062: set while home shows the judge's practice company, or why it cannot. */
export type PracticeNote =
  | { state: 'ready'; period: string; vat: boolean; waiting: number }
  | { state: 'notApproved' | 'signedOut' | 'error' }
  | { state: 'refused'; message: LocalText; again: boolean };

export type HomeOverview = {
  practice?: PracticeNote;
  /** WEB-062: money in the bank and the cash box of the practice company. */
  cash?: Read<Cash>;
  /** ISO date the figures are for. */
  asOf: string;
  /** BPL-020 build state; 'live' shows today, anything else shows the journey. */
  buildState: string;
  /** The company's digit shapes (CMP-023, Blueprint `company.locale.numberSystem`); absent means western. */
  numberSystem?: 'western' | 'eastern_arabic';
  /** Set while the figures come from the simulated month. */
  simulated: boolean;
  today: TodayFacts | null;
  kpis: ReadonlyArray<Kpi>;
  approvals: ReadonlyArray<Approval>;
  /** What waits is not for this person (`shownTo`, parts.ts): the page does not say that nothing waits. */
  waitingClosed?: boolean;
  activity: ReadonlyArray<Activity>;
};
