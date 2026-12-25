// WEB-034: synthetic marketing data shaped by the BPL-055 contract (contracts/blueprint-modules.md, module `marketing`)
// and the consent record of contracts/connector-messaging.md section 6.
// The module configuration mirrors contracts/examples/blueprint-modules-minimal.json (a test checks it).
// Invented names and references; never real data.
import { reword } from '../../lib/reword';

export type Labels = { ar: string; en: string };
export type FilterOp = 'eq' | 'neq' | 'gt' | 'gte' | 'lt' | 'lte' | 'in' | 'not_in' | 'is_set' | 'is_not_set';
export type Filter = { field: string; op: FilterOp; value?: string | number | boolean | Array<string | number | boolean> };
export type Segment = { id: string; audience: 'lead' | 'contact' | 'customer'; filters: Filter[]; visibleToRoles: string[]; labels: Labels };

export const marketing = {
  roles: { manage: ['owner'] },
  consent: { optInRequired: true, unsubscribeRoute: true },
  tracking: { opens: false, clicks: true },
  segments: [
    {
      id: 'contacts_with_mobile', audience: 'contact', filters: [{ field: 'mobile', op: 'is_set' }],
      visibleToRoles: ['owner'], labels: { ar: 'جهات لديها جوال', en: 'Contacts with a mobile' },
    },
    {
      id: 'campaign_leads', audience: 'lead',
      filters: [{ field: 'campaign', op: 'is_set' }, { field: 'campaign.campaign_name', op: 'neq', value: 'internal_test' }],
      visibleToRoles: ['owner'], labels: { ar: 'عملاء محتملون من حملات', en: 'Leads from campaigns' },
    },
  ] as Segment[],
  emailTemplates: [{ id: 'monthly_offer', labels: { ar: 'عرض الشهر', en: 'Monthly offer' } }],
};

/** Field names as the example Blueprint's entities label them; a filter on an unlisted field shows its id. */
export const fieldLabels: Record<string, Labels> = {
  'contact.mobile': { ar: 'الجوال', en: 'Mobile' },
  'lead.campaign': { ar: 'الحملة', en: 'Campaign' },
  'lead.campaign.campaign_name': { ar: 'اسم الحملة', en: 'Campaign name' },
};

/** A `campaign` with its draft `messaging_campaign` and `email_campaign` records, if any. */
export type Campaign = { id: string; name: string; messaging?: { templateName: string }; email?: { templateId: string } };

export const campaigns: readonly Campaign[] = [
  { id: 'cmp-1', name: 'Spring offer', messaging: { templateName: 'spring_offer_v1' }, email: { templateId: 'monthly_offer' } },
  { id: 'cmp-2', name: 'عرض رمضان', messaging: { templateName: 'ramadan_greeting_v2' } },
  { id: 'cmp-3', name: 'Monthly newsletter', email: { templateId: 'monthly_offer' } },
  { id: 'cmp-4', name: 'Trade show follow-up' },
];

export type Channel = 'whatsapp' | 'instagram' | 'messenger' | 'sms';
export type ConsentRecord = {
  consentId: string;
  contactRef: string;
  channel: Channel;
  country: 'SA' | 'AE' | 'EG' | 'QA';
  purpose: 'marketing' | 'utility';
  state: 'granted' | 'revoked';
  /** Tenant-supplied evidence of when consent was given. It never orders records. */
  capturedAt: string;
  /** Set by the platform when the record is appended. The latest one for a key decides. */
  recordedAt: string;
  capturedBy: 'contact' | 'tenant_user' | 'provider';
};

export const contactNames: Record<string, string> = {
  ct_0041: 'Sample Buyer',
  ct_0042: 'مشتري تجريبي',
  ct_0043: 'Sample Planner',
  ct_0044: 'Sample Officer',
};

/** The Arabic of the made-up names above that are not Arabic already. */
const ARABIC: Record<string, string> = {
  'Spring offer': 'عرض الربيع',
  'Monthly newsletter': 'النشرة الشهرية',
  'Trade show follow-up': 'متابعة زوار المعرض',
  'Sample Buyer': 'مسؤول مشتريات تجريبي',
  'Sample Planner': 'منسّق تجريبي',
  'Sample Officer': 'موظف تجريبي',
};
const english = { campaigns, contactNames };
const arabic = reword(english, ARABIC);
/** The sample in the language of the page. */
export const sampleFor = (locale: string): typeof english => (locale === 'ar' ? arabic : english);

const record = (
  consentId: string, contactRef: string, channel: Channel, country: ConsentRecord['country'], purpose: ConsentRecord['purpose'],
  state: ConsentRecord['state'], recordedAt: string, capturedBy: ConsentRecord['capturedBy'], capturedAt = recordedAt,
): ConsentRecord => ({ consentId, contactRef, channel, country, purpose, state, recordedAt, capturedBy, capturedAt });

export const consentRecords: readonly ConsentRecord[] = [
  record('cns-1', 'ct_0041', 'whatsapp', 'SA', 'marketing', 'granted', '2026-11-02T09:00:00Z', 'tenant_user'),
  record('cns-2', 'ct_0042', 'whatsapp', 'SA', 'marketing', 'granted', '2026-11-03T10:00:00Z', 'tenant_user'),
  record('cns-3', 'ct_0042', 'sms', 'SA', 'marketing', 'granted', '2026-11-03T10:05:00Z', 'tenant_user'),
  // One STOP on WhatsApp revokes marketing on every channel (connector-messaging section 6). The sample is a subset:
  // a real STOP also revokes `utility` on the channel it arrived on.
  record('cns-4', 'ct_0042', 'whatsapp', 'SA', 'marketing', 'revoked', '2026-12-01T11:00:00Z', 'contact'),
  record('cns-5', 'ct_0042', 'sms', 'SA', 'marketing', 'revoked', '2026-12-01T11:00:01Z', 'contact'),
  record('cns-6', 'ct_0043', 'whatsapp', 'AE', 'utility', 'granted', '2026-11-10T08:00:00Z', 'tenant_user'),
  record('cns-7', 'ct_0044', 'sms', 'QA', 'marketing', 'revoked', '2026-11-20T14:00:00Z', 'provider'),
];

const keyOf = (r: ConsentRecord) => [r.contactRef, r.channel, r.country, r.purpose].join('|');

/** The record that decides each key (latest `recordedAt`, compared as instants), and the ones it replaced. Newest first. */
export function consentState(records: readonly ConsentRecord[]) {
  const newest = [...records].sort((a, b) => Date.parse(b.recordedAt) - Date.parse(a.recordedAt));
  const seen = new Set<string>();
  const current: ConsentRecord[] = [];
  const earlier: ConsentRecord[] = [];
  for (const r of newest) {
    (seen.has(keyOf(r)) ? earlier : current).push(r);
    seen.add(keyOf(r));
  }
  return { current, earlier };
}

/** Only a granted `marketing` consent covers a campaign; a `utility` one never does. */
export const coversMarketing = (r: ConsentRecord): boolean => r.purpose === 'marketing' && r.state === 'granted';

/** Deny by default: only the module's manage roles. The real check is the gateway's. */
export const maySee = (roleIds: ReadonlyArray<string>): boolean => marketing.roles.manage.some((r) => roleIds.includes(r));

/** A role outside a segment's list never sees it; an empty list means nobody does. */
export const segmentsFor = (roleIds: ReadonlyArray<string>, segments: readonly Segment[] = marketing.segments): Segment[] =>
  segments.filter((s) => s.visibleToRoles.some((r) => roleIds.includes(r)));
