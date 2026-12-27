// PLT-014: pure rules of the factory review screens (text safety, action availability).
import { describe, expect, it } from 'vitest';
import { actionState, countByStatus, evidencedTenants, filterByStatus } from './model';
import { fixtureRequests } from './fixture';
import { plainText, detailLines } from './text';
import { REQUEST_STATUSES, type ComponentRequestRecord } from './types';

const byId = (id: string) => fixtureRequests.find((r) => r.id === id) as ComponentRequestRecord;
const owner = { staffId: 'staff-owner-x', roles: ['owner'] as const };
const READY = byId('CR-0a1b2c3d4e5f6071');

describe('plainText', () => {
  it('replaces bidi and control characters with a visible marker', () => {
    const out = plainText('a\u202eb\u0000c\u200fd\u2066e\ufeff');
    expect(out).toBe('a<U+202E>b<U+0000>c<U+200F>d<U+2066>e<U+FEFF>');
    expect(out).not.toMatch(/[\u202a-\u202e\u2066\u200f\ufeff]/);
  });
  it('marks every character that is drawn as nothing or turns the text, by the Unicode lists', () => {
    // one of each run in Default_Ignorable_Code_Point and Bidi_Control, then the ones that are in neither
    const unseen = [0xad, 0x34f, 0x61c, 0x115f, 0x17b4, 0x180e, 0x200b, 0x202a, 0x2064, 0x2069, 0x3164, 0xfe0f, 0xfeff, 0xffa0, 0xfff0, 0x1bca0, 0x1d173, 0xe0001, 0xe0100, 0x0, 0x7f, 0x85, 0x2028, 0x2029, 0xfff9, 0xfffb];
    for (const cp of unseen) expect(plainText(`a${String.fromCodePoint(cp)}b`)).toBe(`a<U+${cp.toString(16).toUpperCase().padStart(4, '0')}>b`);
    const seen = 'a\tb\nc \u00a0é ضريبة ١٢٪ \u{1F4C4} 中 \ufffd';
    expect(plainText(seen)).toBe(seen);
  });
  it('keeps markup as text and Arabic untouched, cuts long text, tolerates odd values', () => {
    expect(plainText('<script>alert(1)</script>')).toBe('<script>alert(1)</script>');
    expect(plainText('سجل الزيارات')).toBe('سجل الزيارات');
    expect(plainText('x'.repeat(5000)).length).toBe(2001);
    expect(plainText(null)).toBe('');
    expect(plainText({ a: '\u202e' })).toContain('<U+202E>');
    const cyc: Record<string, unknown> = {};
    cyc.self = cyc;
    expect(plainText(cyc)).toBe('');
  });
  it('turns event detail into text lines', () => {
    expect(detailLines({ why: 'x\u202e', n: 2 })).toEqual(['why: x<U+202E>', 'n: 2']);
    expect(detailLines(null)).toEqual([]);
    expect(detailLines([1])).toEqual([]);
  });
});

describe('actionState', () => {
  it('is on for an unrelated reviewer with permission, right status and evidence', () => {
    expect(actionState(READY, owner, 'approve', 2)).toEqual({ enabled: true });
    expect(actionState(READY, owner, 'reject', 2)).toEqual({ enabled: true });
    expect(actionState(READY, owner, 'attest_generalisable', 2)).toEqual({ enabled: true });
  });
  it('is off with no permission, for unknown roles and for a missing staff id (deny by default)', () => {
    expect(actionState(READY, { staffId: 'x', roles: ['support'] }, 'approve', 2)).toEqual({ enabled: false, reason: 'no_permission' });
    expect(actionState(READY, { staffId: 'x', roles: [] }, 'approve', 2)).toEqual({ enabled: false, reason: 'no_permission' });
    expect(actionState(READY, { staffId: '', roles: ['owner'] }, 'approve', 2)).toEqual({ enabled: false, reason: 'separation' });
  });
  it('is off in the wrong status', () => {
    expect(actionState(byId('CR-718293041526a7b8'), owner, 'approve', 2)).toEqual({ enabled: false, reason: 'wrong_status' });
    expect(actionState(READY, owner, 'attest_risk_class', 2)).toEqual({ enabled: false, reason: 'wrong_status' });
  });
  it('shows separation of duties, case-insensitively, for requester, drafter, submitter and attester', () => {
    for (const who of ['AGENT-DISCOVERY', 'agent-drafter']) expect(actionState(READY, { staffId: who, roles: ['owner'] }, 'reject', 2)).toEqual({ enabled: false, reason: 'separation' });
    const attested = byId('CR-4e5f607182930415');
    expect(actionState(attested, { staffId: 'Staff-Fixture-1', roles: ['owner'] }, 'approve', 2)).toEqual({ enabled: false, reason: 'separation' });
    // an earlier attester may still reject (server rule: only approval bars attesters)
    expect(actionState(attested, { staffId: 'staff-fixture-1', roles: ['owner'] }, 'reject', 2)).toEqual({ enabled: true });
  });
  it('never offers plain for a draft with a money field, but offers another class', () => {
    const parked = byId('CR-2c3d4e5f60718293');
    expect(actionState(parked, owner, 'attest_risk_class', 2, 'plain')).toEqual({ enabled: false, reason: 'money_field' });
    expect(actionState(parked, owner, 'attest_risk_class', 2, 'ledger')).toEqual({ enabled: true });
  });
  it('needs a draft attestation or a proven draft, and general evidence, to approve', () => {
    const one = byId('CR-1b2c3d4e5f607182');
    expect(evidencedTenants(one)).toBe(1);
    expect(actionState(one, owner, 'approve', 2)).toEqual({ enabled: false, reason: 'no_generalisation' });
    expect(actionState({ ...one, generalisation: { attested_by: 'someone', attested_at: 'x' } }, owner, 'approve', 2)).toEqual({ enabled: true });
    const unproven = { ...READY, classification: { ...READY.classification, draft: { proven: false, reasons: ['field_type'], has_money_field: false } } };
    expect(actionState(unproven, owner, 'approve', 2)).toEqual({ enabled: false, reason: 'needs_attestation' });
    const stale = { ...unproven, classification: { ...unproven.classification, draft_attested_digest: 'old' } };
    expect(actionState(stale, owner, 'approve', 2)).toEqual({ enabled: false, reason: 'needs_attestation' });
    const good = { ...unproven, classification: { ...unproven.classification, draft_attested_digest: READY.draft_digest, draft_attested_by: 'other' } };
    expect(actionState(good, owner, 'approve', 2)).toEqual({ enabled: true });
  });
  it('asks for a second person and for the warnings before an approval', () => {
    const first = { ...READY, approvals: [{ by: 'Staff-Owner-X', at: 'x' }] };
    expect(actionState(first, owner, 'approve', 2)).toEqual({ enabled: false, reason: 'already_approved' });
    expect(actionState(first, { staffId: 'staff-2', roles: ['owner'] }, 'approve', 2)).toEqual({ enabled: true });
    for (const warnings of [null, undefined, { items: [], seen: '' }, { items: null, seen: 'x' }] as never[])
      expect(actionState({ ...READY, warnings }, owner, 'approve', 2)).toEqual({ enabled: false, reason: 'no_check' });
    expect(actionState(byId('CR-a1526a7b8c9daeb0'), owner, 'approve', 2)).toEqual({ enabled: true }); // told, and still free to decide
    expect(actionState({ ...READY, warnings: null }, owner, 'reject', 2)).toEqual({ enabled: true });
  });
  it('lets anyone with the permission withdraw an approval, and open a request again', () => {
    const done = byId('CR-718293041526a7b8');
    for (const who of ['staff-fixture-9', 'agent-drafter', 'staff-2']) expect(actionState(done, { staffId: who, roles: ['owner'] }, 'withdraw', 2)).toEqual({ enabled: true });
    expect(actionState(done, { staffId: 'x', roles: ['support'] }, 'withdraw', 2)).toEqual({ enabled: false, reason: 'no_permission' });
    expect(actionState(READY, owner, 'withdraw', 2)).toEqual({ enabled: false, reason: 'wrong_status' });
    for (const id of ['CR-b26a7b8c9daeb0c1', 'CR-041526a7b8c9daeb']) expect(actionState(byId(id), owner, 'reopen', 2)).toEqual({ enabled: true });
    const no = byId('CR-8293041526a7b8c9');
    expect(actionState(no, owner, 'reopen', 2)).toEqual({ enabled: false, reason: 'stays_closed' });
    expect(actionState({ ...no, decision: { ...no.decision!, reason: 'quality' } }, owner, 'reopen', 2)).toEqual({ enabled: true });
    expect(actionState(done, owner, 'reopen', 2)).toEqual({ enabled: false, reason: 'wrong_status' });
  });
  it('does not count a tenant without evidence', () => {
    expect(evidencedTenants({ ...READY, tenants: { a: [], b: [{ kind: 'blueprint', id: '/x/1' }] } })).toBe(1);
  });
});

describe('list helpers', () => {
  it('counts and filters by status', () => {
    const c = countByStatus(fixtureRequests);
    expect(REQUEST_STATUSES.every((s) => c[s] >= 1)).toBe(true);
    expect(filterByStatus(fixtureRequests, 'in_review').every((r) => r.status === 'in_review')).toBe(true);
    expect(filterByStatus(fixtureRequests, '')).toHaveLength(fixtureRequests.length);
  });
});
