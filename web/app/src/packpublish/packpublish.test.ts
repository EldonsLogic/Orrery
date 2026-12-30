import { describe, expect, it } from 'vitest';
import { messages } from '../i18n';
import { fixtureDrafts } from './fixture';
import { publishState, slots, stageOf } from './model';
import { createFakePort } from './port';
import type { Me, PackDraft } from './types';

const d = (id: string) => fixtureDrafts.find((x) => x.id === id) as PackDraft;
const founder: Me = { staffId: 'staff-fixture-1' };
const FOUNDER = { ...founder, roles: ['founder' as const] };

describe('pack publish model', () => {
  it('offers a sign-off only for the user\'s own open role, and says why not otherwise', () => {
    const s = slots(d('PD-sample-sa-240'), founder);
    expect(s.find((x) => x.role === 'founder')).toMatchObject({ canSign: true, why: null });
    expect(s.find((x) => x.role === 'market_accountant')).toMatchObject({ canSign: false, why: 'signed' });
    expect(slots({ ...d('PD-sample-eg-311'), myRole: null }, founder).every((x) => !x.canSign && x.why === 'not_your_role')).toBe(true);
    expect(slots(d('PD-sample-qa-120'), founder).every((x) => !x.canSign)).toBe(true);
  });
  it('never offers a second sign-off to a person who already signed', () => {
    const both: Me = { staffId: 'staff-sample-acc-1' };
    expect(slots(d('PD-sample-sa-240'), both).find((x) => x.role === 'founder')).toMatchObject({ canSign: false, why: 'same_person' });
  });
  it('allows publish only with both roles, two people, and the user as one signer', () => {
    expect(publishState(d('PD-sample-sa-240'), founder)).toEqual({ enabled: false, reason: 'missing_signoff' });
    const ready = d('PD-sample-ae-190');
    expect(publishState(ready, { staffId: 'staff-sample-fnd-2' })).toEqual({ enabled: true });
    expect(publishState(ready, founder)).toEqual({ enabled: false, reason: 'not_signer' });
    const same = { ...ready, signOffs: ready.signOffs.map((s) => ({ ...s, signerId: 'x' })) };
    expect(publishState(same, founder)).toEqual({ enabled: false, reason: 'same_person' });
    expect(publishState(d('PD-sample-qa-120'), founder)).toEqual({ enabled: false, reason: 'published' });
    expect(stageOf(ready)).toBe('ready');
    const gone = { ...ready, status: 'withdrawn' as const };
    expect(publishState(gone, { staffId: 'staff-sample-fnd-2' })).toEqual({ enabled: false, reason: 'withdrawn' });
    expect(stageOf(gone)).toBe('withdrawn');
  });
});

describe('fake port', () => {
  it('walks sign, sign, publish with two different people', async () => {
    const eg = d('PD-sample-eg-311');
    const f = createFakePort(FOUNDER);
    expect(await f.signOff(eg, 'founder', '')).toEqual({ ok: true });
    expect(await f.publish(eg, '')).toEqual({ ok: false, code: 'PP-012' });
    expect(await f.signOff(eg, 'market_accountant', '')).toEqual({ ok: false, code: 'PP-010' });
    expect((await f.list()).ok).toBe(true);
  });
  it('refuses the same person twice and unknown drafts', async () => {
    const both = createFakePort({ staffId: 's1', roles: ['founder', 'market_accountant'] });
    expect(await both.signOff(d('PD-sample-eg-311'), 'founder', '')).toEqual({ ok: true });
    expect(await both.signOff(d('PD-sample-eg-311'), 'market_accountant', '')).toEqual({ ok: false, code: 'PP-011' });
    expect(await both.publish({ ...d('PD-sample-eg-311'), id: 'missing' }, '')).toEqual({ ok: false, code: 'PP-020' });
  });
  it('publishes a fully signed draft', async () => {
    const p = createFakePort({ staffId: 'staff-sample-fnd-2', roles: ['founder'] });
    expect(await p.publish(d('PD-sample-ae-190'), '')).toEqual({ ok: true });
    const r = await p.list();
    expect(r.ok && r.drafts.find((x) => x.id === 'PD-sample-ae-190')?.status).toBe('published');
  });
});

const ENGINE = new RegExp(['fra', 'ppe|erp', 'next'].join(''), 'i'); // the engine stays invisible (ADR-0016)

describe('messages', () => {
  const codes = ['PP-001', 'PP-010', 'PP-011', 'PP-012', 'PP-013', 'PP-014', 'PP-015', 'PP-020', 'PP-021', 'PP-022', 'PP-023', 'PP-026', 'PP-030', 'PP-031', 'PP-016', 'PP-017', 'PP-024', 'PP-025', 'PP-032', 'PP-041', 'step_up_failed', 'step_up_locked', 'other'];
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


// CMP-047: what the person at the desk reads after a refusal of the server
import { createHttpPort } from './httpPort';

describe.each(['en', 'ar'] as const)('the sentence for a refused act in %s', (l) => {
  const errors = messages[l].console.packs.errors as Record<string, string>;
  const read = async (kind: 'sign' | 'publish', refusal: { status: number; body: unknown }) => {
    const answers = [{ status: 200, body: { ticket: 'a'.repeat(64) } }, refusal];
    const fetch = (async () => {
      const a = answers.shift()!;
      return new Response(JSON.stringify(a.body), { status: a.status });
    }) as unknown as typeof globalThis.fetch;
    const out = await performAction(createHttpPort({ fetch }), fixtureDrafts[0], kind === 'sign' ? { kind, role: 'founder' } : { kind }, '123456');
    return out.kind === 'error' ? errors[outcomeMessageKey(out.code, errors)] : out.kind;
  };
  it.each(['sign', 'publish'] as const)('is the one of its own code, never "not known" (%s)', async (kind) => {
    for (const code of ['PP-023', 'PP-026']) {
      const text = await read(kind, { status: 409, body: { code } });
      expect(text, code).toBe(errors[code]);
      expect([errors['PP-041'], errors.other, undefined]).not.toContain(text);
    }
  });
  it.each(['sign', 'publish'] as const)('says "not known" for an answer the client does not know (%s)', async (kind) => {
    for (const body of [{ code: 'PP-999' }, { code: 7 }, {}, null]) expect(await read(kind, { status: 409, body })).toBe(errors['PP-041']);
  });
});

// partner review of PR 504: running the confirm action (items 3, 6, 9)
import { performAction, outcomeMessageKey } from './model';
import type { PackPublishPort } from './port';

const stub = (r: unknown): PackPublishPort => ({
  list: async () => ({ ok: false, code: 'x' }),
  signOff: async () => r as never,
  publish: async () => r as never,
});

describe('performAction', () => {
  it('returns the refusal code of the port as an error outcome, for sign-off and publish', async () => {
    const refusal = { ok: false, code: 'PP-012' };
    expect(await performAction(stub(refusal), fixtureDrafts[0], { kind: 'sign', role: 'founder' })).toEqual({ kind: 'error', code: 'PP-012' });
    expect(await performAction(stub(refusal), fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'error', code: 'PP-012' });
  });
  it('turns a thrown or rejected call into the "unavailable" error, never a success', async () => {
    const boom: PackPublishPort = { list: async () => ({ ok: false, code: 'x' }), signOff: async () => { throw new Error('down'); }, publish: () => Promise.reject(new Error('down')) };
    expect(await performAction(boom, fixtureDrafts[0], { kind: 'sign', role: 'founder' })).toEqual({ kind: 'error', code: 'unavailable' });
    expect(await performAction(boom, fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'error', code: 'unavailable' });
  });
  it('treats anything but an explicit ok as a refusal (fails closed)', async () => {
    expect(await performAction(stub(undefined), fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'error', code: 'unavailable' });
    expect(await performAction(stub({ ok: 'yes' }), fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'error', code: 'unavailable' });
  });
  it('a success is its own outcome kind, so an error code can never look like one', async () => {
    expect(await performAction(stub({ ok: true }), fixtureDrafts[0], { kind: 'sign', role: 'founder' })).toEqual({ kind: 'signed' });
    expect(await performAction(stub({ ok: true }), fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'published' });
    expect(await performAction(stub({ ok: false, code: 'signed' }), fixtureDrafts[0], { kind: 'publish' })).toEqual({ kind: 'error', code: 'signed' });
  });
});

describe('outcomeMessageKey', () => {
  it.each(['en', 'ar'] as const)('maps PP-012, unavailable and unknown codes to a sentence in %s', (l) => {
    const e = messages[l].console.packs.errors as Record<string, string>;
    for (const c of ['PP-012', 'unavailable', 'PP-002', 'PP-003', 'PP-040', 'PP-063']) expect(e[outcomeMessageKey(c, e)], c).toBeTruthy();
    for (const c of ['PP-012', 'PP-002', 'PP-003', 'PP-040', 'PP-063']) expect(outcomeMessageKey(c, e), c).toBe(c);
    expect(outcomeMessageKey('PP-999', e)).toBe('other');
    expect(outcomeMessageKey('signed', e)).toBe('other');
  });
});

describe('fake port sample signer names', () => {
  it('does not put English words in a signer name', async () => {
    const f = createFakePort({ staffId: 'staff-fixture-9', roles: ['founder'] });
    expect(await f.signOff(d('PD-sample-sa-240'), 'founder', '')).toEqual({ ok: true });
    const r = await f.list();
    const signed = r.ok ? r.drafts.find((x) => x.id === 'PD-sample-sa-240') : undefined;
    expect(signed?.signOffs.some((x) => /you/i.test(x.signerName))).toBe(false);
  });
});

// Eldon's re-check of PR 504, items 3 and 10: the confirm click and the reload after cleanup (no jsdom in this
// repo: the component calls these two functions, so the tests drive them exactly as the button does).
import { createReloader, runConfirm, type Outcome, type PendingAction } from './model';
import type { ListResult } from './port';

const okPort = (): PackPublishPort => ({ list: async () => ({ ok: true, me: founder, drafts: [] }), signOff: async () => ({ ok: true }), publish: async () => ({ ok: true }) });
function confirmHarness(port: PackPublishPort, pending: PendingAction | null = { kind: 'publish' }, active = () => true) {
  const log: string[] = [];
  const state = { pending, busy: false, outcome: null as Outcome | null };
  const run = () => runConfirm({
    port, draft: fixtureDrafts[0], pending: state.pending, busy: state.busy, isActive: active,
    setBusy: (b) => { state.busy = b; log.push(`busy:${b}`); },
    setPending: (p) => { state.pending = p; log.push('pending:cleared'); },
    setOutcome: (o) => { state.outcome = o; log.push(`outcome:${o.kind}`); },
    onDone: () => log.push('reload'),
  });
  return { state, log, run };
}

describe('confirm click (item 3)', () => {
  it.each(['en', 'ar'] as const)('a refusing port clears the pending action, shows the localized sentence and skips the reload in %s', async (l) => {
    const h = confirmHarness({ ...okPort(), publish: async () => ({ ok: false, code: 'PP-012' }) });
    await h.run();
    expect(h.state.pending).toBeNull();
    expect(h.state.outcome).toEqual({ kind: 'error', code: 'PP-012' });
    expect(h.log).not.toContain('reload');
    const errors = messages[l].console.packs.errors as Record<string, string>;
    expect(errors[outcomeMessageKey('PP-012', errors)]).toBe(errors['PP-012']);
    expect(errors['PP-012']).not.toContain('PP-012');
  });
  it.each(['en', 'ar'] as const)('a rejecting port shows "unavailable" in %s, clears pending and does not reload', async (l) => {
    const h = confirmHarness({ ...okPort(), signOff: async () => { throw new Error('down'); } }, { kind: 'sign', role: 'founder' });
    await h.run();
    expect(h.state.pending).toBeNull();
    expect(h.state.outcome).toEqual({ kind: 'error', code: 'unavailable' });
    expect(h.log).not.toContain('reload');
    const errors = messages[l].console.packs.errors as Record<string, string>;
    expect(errors[outcomeMessageKey('unavailable', errors)]).toBe(errors.unavailable);
  });
  it.each(['PP-016', 'PP-020', 'PP-021', 'PP-023', 'PP-024', 'PP-025', 'PP-026', 'PP-041'])('%s means the list is old or the outcome is not known: it is read again', async (code) => {
    const h = confirmHarness({ ...okPort(), publish: async () => ({ ok: false, code }) });
    await h.run();
    expect(h.state.outcome).toEqual({ kind: 'error', code });
    expect(h.log.filter((x) => x === 'reload')).toHaveLength(1);
  });
  it('a success reloads once', async () => {
    const h = confirmHarness(okPort());
    await h.run();
    expect(h.state.outcome).toEqual({ kind: 'published' });
    expect(h.log.filter((x) => x === 'reload')).toHaveLength(1);
  });
  it('does nothing without a pending action or while busy', async () => {
    const a = confirmHarness(okPort(), null);
    await a.run();
    expect(a.log).toEqual([]);
    const b = confirmHarness(okPort());
    b.state.busy = true;
    await b.run();
    expect(b.log).toEqual([]);
  });
});

describe('a confirm or reload that finishes after cleanup (item 10)', () => {
  it('a confirm that succeeds after the detail was closed sets no detail state but still tells the screen', async () => {
    let alive = true;
    let release: (r: { ok: true }) => void = () => undefined;
    const h = confirmHarness({ ...okPort(), publish: () => new Promise((r) => { release = r; }) }, { kind: 'publish' }, () => alive);
    const done = h.run();
    alive = false; // detail closed or another draft opened while the request is in flight
    release({ ok: true });
    await done;
    expect(h.log).toEqual(['busy:true', 'reload']);
  });
  it('a refusal that arrives after the detail was closed sets nothing and does not reload', async () => {
    let alive = true;
    let release: (r: { ok: false; code: string }) => void = () => undefined;
    const h = confirmHarness({ ...okPort(), publish: () => new Promise((r) => { release = r; }) }, { kind: 'publish' }, () => alive);
    const done = h.run();
    alive = false;
    release({ ok: false, code: 'PP-012' });
    await done;
    expect(h.log).toEqual(['busy:true']);
  });
  it('the reloader starts no list call after stop, and drops a stale answer', async () => {
    const calls: Array<(r: ListResult) => void> = [];
    const seen: unknown[] = [];
    const rl = createReloader(() => new Promise<ListResult>((r) => { calls.push(r); }), (r) => seen.push(r));
    rl.start();
    rl.reload(); // newer call: the first answer is stale
    calls[0]({ ok: false, code: 'stale' });
    calls[1]({ ok: false, code: 'fresh' });
    await Promise.resolve();
    await Promise.resolve();
    expect(seen).toEqual([{ ok: false, code: 'fresh' }]);
    rl.stop();
    rl.reload();
    expect(calls).toHaveLength(2);
  });
  it('an answer that arrives after stop is dropped', async () => {
    let answer: (r: ListResult) => void = () => undefined;
    const seen: unknown[] = [];
    const rl = createReloader(() => new Promise<ListResult>((r) => { answer = r; }), (r) => seen.push(r));
    rl.start();
    rl.stop();
    answer({ ok: false, code: 'late' });
    await Promise.resolve();
    expect(seen).toEqual([]);
  });
});
