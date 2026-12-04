import { describe, expect, it } from 'vitest';
import { messages } from '../i18n';
import { fixtureDrafts } from './fixture';
import { publishState, slots, stageOf } from './model';
import { createFakePort } from './port';
import type { Me, PackDraft } from './types';

const d = (id: string) => fixtureDrafts.find((x) => x.id === id) as PackDraft;
const founder: Me = { staffId: 'staff-fixture-1', roles: ['founder'] };
const nobody: Me = { staffId: 'staff-fixture-5', roles: [] };

describe('pack publish model', () => {
  it('offers a sign-off only for the user\'s own open role, and says why not otherwise', () => {
    const s = slots(d('PD-sample-sa-240'), founder);
    expect(s.find((x) => x.role === 'founder')).toMatchObject({ canSign: true, why: null });
    expect(s.find((x) => x.role === 'market_accountant')).toMatchObject({ canSign: false, why: 'signed' });
    expect(slots(d('PD-sample-eg-311'), nobody).every((x) => !x.canSign && x.why === 'not_your_role')).toBe(true);
    expect(slots(d('PD-sample-qa-120'), founder).every((x) => !x.canSign)).toBe(true);
  });
  it('never offers a second sign-off to a person who already signed', () => {
    const both: Me = { staffId: 'staff-sample-acc-1', roles: ['founder', 'market_accountant'] };
    expect(slots(d('PD-sample-sa-240'), both).find((x) => x.role === 'founder')).toMatchObject({ canSign: false, why: 'same_person' });
  });
  it('allows publish only with both roles, two people, and the user as one signer', () => {
    expect(publishState(d('PD-sample-sa-240'), founder)).toEqual({ enabled: false, reason: 'missing_signoff' });
    const ready = d('PD-sample-ae-190');
    expect(publishState(ready, { staffId: 'staff-sample-fnd-2', roles: ['founder'] })).toEqual({ enabled: true });
    expect(publishState(ready, founder)).toEqual({ enabled: false, reason: 'not_signer' });
    const same = { ...ready, signOffs: ready.signOffs.map((s) => ({ ...s, signerId: 'x' })) };
    expect(publishState(same, founder)).toEqual({ enabled: false, reason: 'same_person' });
    expect(publishState(d('PD-sample-qa-120'), founder)).toEqual({ enabled: false, reason: 'published' });
    expect(stageOf(ready)).toBe('ready');
  });
});

describe('fake port', () => {
  it('walks sign, sign, publish with two different people', async () => {
    const draftId = 'PD-sample-eg-311';
    const f = createFakePort(founder);
    expect(await f.signOff(draftId, 'founder')).toEqual({ ok: true });
    expect(await f.publish(draftId)).toEqual({ ok: false, code: 'PP-012' });
    expect(await f.signOff(draftId, 'market_accountant')).toEqual({ ok: false, code: 'PP-010' });
    expect((await f.list()).ok).toBe(true);
  });
  it('refuses the same person twice and unknown drafts', async () => {
    const both = createFakePort({ staffId: 's1', roles: ['founder', 'market_accountant'] });
    expect(await both.signOff('PD-sample-eg-311', 'founder')).toEqual({ ok: true });
    expect(await both.signOff('PD-sample-eg-311', 'market_accountant')).toEqual({ ok: false, code: 'PP-011' });
    expect(await both.publish('missing')).toEqual({ ok: false, code: 'PP-020' });
  });
  it('publishes a fully signed draft', async () => {
    const p = createFakePort({ staffId: 'staff-sample-fnd-2', roles: ['founder'] });
    expect(await p.publish('PD-sample-ae-190')).toEqual({ ok: true });
    const r = await p.list();
    expect(r.ok && r.drafts.find((x) => x.id === 'PD-sample-ae-190')?.status).toBe('published');
  });
});

const ENGINE = new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i'); // the engine stays invisible (ADR-0016)

describe('messages', () => {
  const codes = ['PP-001', 'PP-010', 'PP-011', 'PP-012', 'PP-013', 'PP-014', 'PP-015', 'PP-020', 'PP-021', 'PP-022', 'PP-030', 'PP-031', 'other'];
  it.each(['en', 'ar'] as const)('has a plain sentence for every error code in %s, with no code or engine name', (l) => {
    const e = messages[l].console.packs.errors as Record<string, string>;
    for (const c of codes) {
      expect(e[c], c).toBeTruthy();
      expect(e[c]).not.toMatch(/PP-\d/);
      expect(e[c]).not.toMatch(ENGINE);
    }
    expect(JSON.stringify(messages[l].console.packs)).not.toMatch(ENGINE);
  });
});
