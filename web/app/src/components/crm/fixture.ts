// WEB-031: synthetic CRM data shaped by the BPL-052 contract (contracts/blueprint-modules.md, module `crm`).
// The module configuration mirrors contracts/examples/blueprint-modules-minimal.json (a test checks it).
// Invented names, numbers and amounts; never real data. Amounts are decimal strings.
import { reword } from '../../lib/reword';
import { hiddenFields, type FieldSet } from '../../records/access';
import type { ToolDef } from '../../records/types';

export type Labels = { ar: string; en: string };
export type Stage = { id: string; kind: 'open' | 'won' | 'lost'; probabilityPercent: number; labels: Labels };
export type ActivityType = 'call' | 'meeting' | 'visit' | 'note' | 'follow_up';
export type Activity = { id: string; type: ActivityType; subject: string; due: string };
export type Lead = { id: string; name: string; mobile: string; sourceId: string; campaign?: string; activities: Activity[] };
export type Opportunity = {
  id: string;
  title: string;
  customer: string;
  contact: string;
  mobile: string;
  value: string;
  stageId: string;
  /** Set by the system inside the open part of the pipeline; record state, never a stage. */
  state?: 'quotation' | 'replied';
  lostReasonId?: string;
  campaign?: string;
  activities: Activity[];
};

export const crm = {
  roles: { manage: ['owner'], work: ['sales_rep'] },
  stages: [
    { id: 'qualify', kind: 'open', probabilityPercent: 10, labels: { ar: 'تأهيل', en: 'Qualify' } },
    { id: 'proposal', kind: 'open', probabilityPercent: 50, labels: { ar: 'عرض سعر', en: 'Proposal' } },
    { id: 'negotiation', kind: 'open', probabilityPercent: 75, labels: { ar: 'تفاوض', en: 'Negotiation' } },
    { id: 'won', kind: 'won', probabilityPercent: 100, labels: { ar: 'تم الكسب', en: 'Won' } },
    { id: 'lost', kind: 'lost', probabilityPercent: 0, labels: { ar: 'خسارة', en: 'Lost' } },
  ] as Stage[],
  leadSources: [
    { id: 'referral', labels: { ar: 'توصية', en: 'Referral' } },
    { id: 'exhibition', labels: { ar: 'معرض', en: 'Exhibition' } },
  ],
  lostReasons: [{ id: 'price', labels: { ar: 'السعر', en: 'Price' } }],
  activityTypes: ['call', 'meeting', 'visit', 'note', 'follow_up'] as ActivityType[],
};

export const currency = 'SAR';

export const leads: readonly Lead[] = [
  {
    id: 'lead-1', name: 'Sample Bakery Group', mobile: '+966 50 000 0101', sourceId: 'referral', campaign: 'Spring offer',
    activities: [
      { id: 'a1', type: 'call', subject: 'Introduce the delivery service', due: '2026-12-14' },
      { id: 'a2', type: 'follow_up', subject: 'Send the product list', due: '2026-12-17' },
    ],
  },
  { id: 'lead-2', name: 'مؤسسة المثال للتموين', mobile: '+966 50 000 0102', sourceId: 'exhibition', activities: [] },
  {
    id: 'lead-3', name: 'Example Clinics', mobile: '+966 50 000 0103', sourceId: 'exhibition',
    activities: [{ id: 'a3', type: 'visit', subject: 'Visit the main branch', due: '2026-12-21' }],
  },
];

export const opportunities: readonly Opportunity[] = [
  {
    id: 'opp-1', title: 'Annual supply agreement', customer: 'Demo Hotels Co', contact: 'Sample Buyer', mobile: '+966 50 000 0201',
    value: '48000.00', stageId: 'qualify', campaign: 'Spring offer',
    activities: [{ id: 'a4', type: 'meeting', subject: 'Agree the delivery schedule', due: '2026-12-15' }],
  },
  { id: 'opp-2', title: 'تجهيز فرع جديد', customer: 'شركة المثال التجارية', contact: 'مشتري تجريبي', mobile: '+966 50 000 0202', value: '12500.00', stageId: 'qualify', activities: [] },
  {
    id: 'opp-3', title: 'Cold room equipment', customer: 'Example Foods', contact: 'Sample Manager', mobile: '+966 50 000 0203',
    value: '86000.00', stageId: 'proposal', state: 'quotation',
    activities: [
      { id: 'a5', type: 'note', subject: 'Asked for payment in two parts', due: '2026-12-08' },
      { id: 'a6', type: 'follow_up', subject: 'Confirm the quotation arrived', due: '2026-12-13' },
    ],
  },
  { id: 'opp-4', title: 'Staff meal programme', customer: 'Sample Trading Co', contact: 'Sample Officer', mobile: '+966 50 000 0204', value: '30000.00', stageId: 'negotiation', state: 'replied', activities: [] },
  { id: 'opp-5', title: 'Opening event catering', customer: 'Demo Stores', contact: 'Sample Planner', mobile: '+966 50 000 0205', value: '9000.00', stageId: 'won', activities: [] },
  { id: 'opp-6', title: 'Warehouse shelving', customer: 'Demo Logistics', contact: 'Sample Lead Hand', mobile: '+966 50 000 0206', value: '22000.00', stageId: 'lost', lostReasonId: 'price', activities: [] },
];

/** The Arabic of the made-up names and notes above that are not Arabic already. */
const ARABIC: Record<string, string> = {
  'Sample Bakery Group': 'مجموعة مخابز المثال',
  'Example Clinics': 'عيادات المثال',
  'Demo Hotels Co': 'شركة الفنادق النموذجية',
  'Example Foods': 'أغذية المثال',
  'Sample Trading Co': 'الشركة النموذجية للتجارة',
  'Demo Stores': 'المتاجر النموذجية',
  'Demo Logistics': 'الشركة النموذجية للخدمات اللوجستية',
  'Annual supply agreement': 'اتفاقية توريد سنوية',
  'Cold room equipment': 'تجهيزات غرفة تبريد',
  'Staff meal programme': 'وجبات الموظفين',
  'Opening event catering': 'ضيافة حفل الافتتاح',
  'Warehouse shelving': 'رفوف للمستودع',
  'Sample Buyer': 'مسؤول مشتريات تجريبي',
  'Sample Manager': 'مدير تجريبي',
  'Sample Officer': 'موظف تجريبي',
  'Sample Planner': 'منسّق تجريبي',
  'Sample Lead Hand': 'مشرف تجريبي',
  'Spring offer': 'عرض الربيع',
  'Introduce the delivery service': 'التعريف بخدمة التوصيل',
  'Send the product list': 'إرسال قائمة المنتجات',
  'Visit the main branch': 'زيارة الفرع الرئيسي',
  'Agree the delivery schedule': 'الاتفاق على مواعيد التسليم',
  'Asked for payment in two parts': 'طلب السداد على دفعتين',
  'Confirm the quotation arrived': 'التأكد من وصول عرض السعر',
};
const english = { leads, opportunities };
const arabic = reword(english, ARABIC);
/** The sample in the language of the page. */
export const sampleFor = (locale: string): typeof english => (locale === 'ar' ? arabic : english);

export const openStages = crm.stages.filter((s) => s.kind === 'open');
export const inStage = (stageId: string, rows: readonly Opportunity[] = opportunities) => rows.filter((o) => o.stageId === stageId);

// Whole hundredths in BigInt: exact, no floating point.
const minor = (s: string) => {
  const [whole, fraction = ''] = s.split('.');
  return BigInt(whole + `${fraction}00`.slice(0, 2));
};
const decimal = (m: bigint) => {
  const s = m.toString().padStart(3, '0');
  return `${s.slice(0, -2)}.${s.slice(-2)}`;
};

/**
 * `crm.pipeline_value`, `crm.weighted_pipeline_value` and the per-stage values over exactly the rows given, so a
 * row-scoped list never shows totals for records the caller cannot see. The weighted value rounds half up.
 */
export function totalsOf(rows: readonly Opportunity[]) {
  let value = BigInt(0);
  let weightedHundredths = BigInt(0);
  const stages: Record<string, string> = {};
  for (const s of openStages) {
    const sum = inStage(s.id, rows).reduce((a, o) => a + minor(o.value), BigInt(0));
    stages[s.id] = decimal(sum);
    value += sum;
    weightedHundredths += sum * BigInt(s.probabilityPercent);
  }
  return { value: decimal(value), weighted: decimal((weightedHundredths + BigInt(50)) / BigInt(100)), stages };
}

// Per-role hidden fields, in the shape the record screens read from a tool (records/access.ts).
const fieldAccess: Record<'lead' | 'opportunity', NonNullable<ToolDef['field_access']>> = {
  lead: { hidden_by_role: { sales_rep: ['mobile'] }, read_only_by_role: {} },
  opportunity: { hidden_by_role: { sales_rep: ['mobile'] }, read_only_by_role: {} },
};
export const hiddenFor = (entity: keyof typeof fieldAccess, roleIds: ReadonlyArray<string>): FieldSet =>
  hiddenFields([{ field_access: fieldAccess[entity] } as ToolDef], { roleIds });

/** Deny by default: only the module's manage and work roles. The real check is the gateway's. */
export const maySee = (roleIds: ReadonlyArray<string>): boolean =>
  [...crm.roles.manage, ...crm.roles.work].some((r) => roleIds.includes(r));
