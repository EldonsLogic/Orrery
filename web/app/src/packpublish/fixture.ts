import type { PackDraft, SignRole } from './types';

/** Synthetic data only: invented packs, values, signers and references. Nothing here is a real rate or law. */
export const FIXTURE_NOW_ISO = '2026-01-15T09:30:00Z';
/** The in-memory port has no roster: the sample person brings their roles. */
export type FakeMe = { staffId: string; roles: ReadonlyArray<SignRole> };
export const FIXTURE_ME: FakeMe = { staffId: 'staff-fixture-1', roles: ['founder'] };

/** An invented fingerprint: the in-memory port has no files and signs nothing. */
const digestOf = (of: string) => `sha256:${Array.from({ length: 32 }, (_, i) => ((of.charCodeAt(i % of.length) * 31 + i * 47) % 256).toString(16).padStart(2, '0')).join('')}`;
const ev = (id: string, note: string) => ({ id, note, sha256: digestOf(id) });
const acc = (signedAt: string) => ({ role: 'market_accountant' as const, signerId: 'staff-sample-acc-1', signerName: 'Sample Accountant', signedAt });
const fnd = (signedAt: string) => ({ role: 'founder' as const, signerId: 'staff-sample-fnd-2', signerName: 'Sample Founder', signedAt });

type Sample = Omit<PackDraft, 'baseDigest' | 'basePublished' | 'statementDigest' | 'myRole' | 'changes'> & { changes: ReadonlyArray<Omit<PackDraft['changes'][number], 'op'>> };
const samples: ReadonlyArray<Sample> = [
  {
    id: 'PD-sample-sa-240', country: 'SA', packId: 'pack-sa-sample', version: '2.4.0', baseVersion: '2.3.1', changeKind: 'scheduled', reviewRef: null, status: 'draft',
    evidence: [ev('evidence-sample-001', 'Sample notice A, change of a reporting threshold'), ev('evidence-sample-002', 'Sample circular B, new field on the return')],
    changes: [
      { path: 'tax/rates.json', field: 'sampleRates.standard', before: '10.00', after: '11.00', class: 'statutory' },
      { path: 'tax/rates.json', field: 'sampleThresholds.registration', before: '1000', after: '1200', class: 'statutory' },
      { path: 'reports/return.json', field: 'sampleReturn.showZeroRows', before: 'false', after: 'true', class: 'product_choice' },
    ],
    signOffs: [acc('2026-01-14T15:02:00Z')],
  },
  {
    id: 'PD-sample-ae-190', country: 'AE', packId: 'pack-ae-sample', version: '1.9.0', baseVersion: '1.8.0', changeKind: 'scheduled', reviewRef: null, status: 'draft',
    evidence: [ev('evidence-sample-003', 'Sample guidance C, new invoice field')],
    changes: [{ path: 'einvoice/fields.json', field: 'sampleInvoice.buyerReference', before: 'optional', after: 'required', class: 'statutory' }],
    signOffs: [acc('2026-01-14T10:11:00Z'), fnd('2026-01-14T16:45:00Z')],
  },
  {
    id: 'PD-sample-eg-311', country: 'EG', packId: 'pack-eg-sample', version: '3.1.1', baseVersion: '3.1.0', changeKind: 'urgent', reviewRef: 'review-sample-eg-014', status: 'draft',
    evidence: [ev('evidence-sample-004', 'Sample decree D, effective at short notice'), ev('evidence-sample-005', 'Sample note E from the market accountant')],
    changes: [
      { path: 'tax/rates.json', field: 'sampleRates.reduced', before: '5.00', after: '7.00', class: 'statutory' },
      { path: 'labels.json', field: 'sampleLabels.reducedRate', before: 'Reduced rate', after: 'Reduced rate (updated)', class: 'product_choice' },
    ],
    signOffs: [],
  },
  {
    id: 'PD-sample-qa-120', country: 'QA', packId: 'pack-qa-sample', version: '1.2.0', baseVersion: '1.1.0', changeKind: 'scheduled', reviewRef: null, status: 'published',
    evidence: [ev('evidence-sample-006', 'Sample circular F')],
    changes: [{ path: 'calendar.json', field: 'sampleCalendar.weekendDays', before: 'Fri, Sat', after: 'Fri, Sat, Sun', class: 'product_choice' }],
    signOffs: [acc('2026-01-10T08:00:00Z'), fnd('2026-01-10T09:20:00Z')],
    publishedAt: '2026-01-10T09:40:00Z',
  },
];

export const fixtureDrafts: ReadonlyArray<PackDraft> = samples.map((d) => ({
  ...d, baseDigest: digestOf(d.packId + d.baseVersion), basePublished: true, statementDigest: digestOf(d.id), myRole: FIXTURE_ME.roles[0], changes: d.changes.map((c) => ({ ...c, op: 'changed' as const })),
}));
