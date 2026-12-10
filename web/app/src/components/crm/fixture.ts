// WEB-031: synthetic CRM data shaped by the BPL-052 contract (contracts/blueprint-modules.md, module `crm`).
// The module configuration mirrors contracts/examples/blueprint-modules-minimal.json (a test checks it).
// Invented names, numbers and amounts; never real data. Amounts are decimal strings and the totals are
// precomputed here, as the host will send them: the screens do no money arithmetic.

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

export const stageTotals: Readonly<Record<string, string>> = { qualify: '60500.00', proposal: '86000.00', negotiation: '30000.00' };
/** `crm.pipeline_value` and `crm.weighted_pipeline_value`, as computed outside the screen. */
export const pipelineTotals = { value: '176500.00', weighted: '71550.00' };

export const openStages = crm.stages.filter((s) => s.kind === 'open');
export const inStage = (stageId: string, rows: readonly Opportunity[] = opportunities) => rows.filter((o) => o.stageId === stageId);

/** Deny by default: only the module's manage and work roles. The real check is the gateway's. */
export const maySee = (roleIds: ReadonlyArray<string>): boolean =>
  [...crm.roles.manage, ...crm.roles.work].some((r) => roleIds.includes(r));
