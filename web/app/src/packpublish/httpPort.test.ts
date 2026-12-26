// WEB-050: the port over the staff routes, against the contract file the desk is tested against too (ADR-0150).
import { afterEach, describe, expect, it, vi } from 'vitest';
import contract from '../../../../contracts/pack-publish-routes.json';
import { messages } from '../i18n';
import { CODES, createHttpPort, FORMATS, LIMITS, packsLive, publishBinding, signOffBinding } from './httpPort';
import { outcomeMessageKey } from './model';
import type { PackDraft } from './types';

type Call = { url: string; init: RequestInit };
type Reply = { status?: number; body?: unknown } | Error;
const TICKET = 'a'.repeat(64);
const { list, bindings } = contract.example;

/** Answers in order; the last answer repeats. */
function server(...replies: Reply[]) {
  const calls: Call[] = [];
  const fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const r = replies[Math.min(calls.length, replies.length) - 1];
    if (r instanceof Error) throw r;
    return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
  }) as unknown as typeof globalThis.fetch;
  return { calls, port: createHttpPort({ fetch }), sent: (i: number) => JSON.parse(String(calls[i].init.body)) as Record<string, unknown> };
}
const load = async (body: unknown = list) => {
  const r = await server({ body }).port.list();
  if (!r.ok) throw new Error(r.code);
  return r;
};
const draft = async (): Promise<PackDraft> => (await load()).drafts[0];
const changed = (patch: object) => ({ ...list, drafts: [{ ...list.drafts[0], ...patch }] });

afterEach(() => vi.unstubAllEnvs());

describe('switch', () => {
  it('is off unless the build says exactly 1', () => {
    expect(packsLive()).toBe(false);
    for (const [v, on] of [['1', true], ['true', false], ['', false]] as const) {
      vi.stubEnv('NEXT_PUBLIC_PACKS_LIVE', v);
      expect(packsLive()).toBe(on);
    }
  });
});

describe('the list', () => {
  it('reads the contract example, with values that are missing as null', async () => {
    const r = await load();
    expect(r.me).toEqual({ staffId: 'staff:founder-a' });
    expect(r.drafts[0]).toMatchObject({ id: 'sa-020', myRole: 'founder', basePublished: false, status: 'draft' });
    expect(r.drafts[0].changes.find((c) => c.field === 'limits')).toMatchObject({ path: 'pack.json', op: 'added', before: null });
    expect(r.drafts[0]).not.toHaveProperty('publishedAt');
  });
  it.each([
    ['a role that does not exist', changed({ myRole: 'platform_admin' })],
    ['no role field', changed({ myRole: undefined })],
    ['an id that could change the path', changed({ id: '../publish/x' })],
    ['a change without its new value', changed({ changes: [{ ...list.drafts[0].changes[1], after: null }] })],
    ['a third sign-off', changed({ signOffs: [...list.drafts[0].signOffs, list.drafts[0].signOffs[0]] })],
    ['an urgent change without a review', changed({ reviewRef: null })],
    ['a country we do not serve', changed({ country: 'XX' })],
    ['a pack id the desk would not save', changed({ packId: 'SA pack' })],
    ['a version with a part longer than nine digits', changed({ version: '0.1234567890.0' })],
    ['a version with a leading zero', changed({ version: '0.02.0' })],
    ['a base version that is not one', changed({ baseVersion: '0.1' })],
    ['no person', { drafts: [] }],
    ['no list', { me: list.me }],
  ])('refuses the whole list for %s', async (_, body) => {
    expect(await server({ body }).port.list()).toEqual({ ok: false, code: 'unavailable' });
  });
  it('has the formats of the contract', async () => {
    expect(Object.fromEntries(Object.entries(FORMATS).map(([name, rule]) => [name, rule.source]))).toEqual(contract.formats);
    expect((await load(changed({ version: '999999999.0.10', packId: 'sa_food2' }))).drafts).toHaveLength(1);
  });
  it('has the limits of the contract, and counts a note in characters', async () => {
    expect(LIMITS).toEqual(contract.limits);
    const e = list.drafts[0].evidence[0];
    const many = (n: number, note: string) => changed({ evidence: Array.from({ length: n }, (_, i) => ({ ...e, id: `evidence:${i}`, note })) });
    expect((await load(many(100, '\u{1F4C4}'.repeat(200)))).drafts[0].evidence).toHaveLength(100);
    for (const body of [many(101, 'x'), many(1, '\u{1F4C4}'.repeat(201)), many(1, 'x'.repeat(201))]) {
      expect(await server({ body }).port.list()).toEqual({ ok: false, code: 'unavailable' });
    }
  });
  it('keeps the refusal code of the server and never its text', async () => {
    expect(await server({ status: 403, body: { code: 'PP-017', message: 'x' } }).port.list()).toEqual({ ok: false, code: 'PP-017' });
    expect(await server({ status: 401 }).port.list()).toEqual({ ok: false, code: 'PP-017' });
    expect(await server({ status: 500, body: { code: 'boom' } }).port.list()).toEqual({ ok: false, code: 'unavailable' });
    expect(await server(new Error('down')).port.list()).toEqual({ ok: false, code: 'unavailable' });
  });
});

describe('what a person agrees to', () => {
  it('has the digests of the contract', async () => {
    const d = await draft();
    const flat = (b: { action: string; target: string; digest: string }) => [b.action, b.target, b.digest];
    expect(flat(await signOffBinding(d, 'founder'))).toEqual(bindings.signOffAsFounder);
    expect(flat(await signOffBinding(d, 'market_accountant'))).toEqual(bindings.signOffAsAccountant);
    expect(flat(await publishBinding(d))).toEqual(bindings.publish);
    expect(flat(await publishBinding({ ...d, signOffs: [...d.signOffs].reverse() }))).toEqual(bindings.publish);
  });
  it('changes with every part that is shown', async () => {
    const d = await draft();
    const other: PackDraft[] = [
      { ...d, reviewRef: 'review:sa:02' }, { ...d, evidence: [{ ...d.evidence[0], note: 'Other' }] }, { ...d, country: 'AE' },
      { ...d, changes: d.changes.map((c, i) => (i ? c : { ...c, class: 'product_choice' as const })) }, { ...d, changes: d.changes.slice(1) },
    ];
    const all = await Promise.all([d, ...other].map(async (x) => (await signOffBinding(x, 'founder')).digest));
    expect(new Set(all).size).toBe(all.length);
  });
});

describe('an act', () => {
  it('pays with the code first, then sends the digest and the ticket and nothing about who signs', async () => {
    const d = await draft();
    const s = server({ body: { ticket: TICKET } }, { body: { status: 'signed' } });
    expect(await s.port.signOff(d, 'founder', '123456')).toEqual({ ok: true });
    expect(s.calls.map((c) => [c.init.method, c.url])).toEqual([['POST', '/v1/staff/step-up'], ['POST', '/v1/staff/packs/sign-off/sa-020']]);
    const digest = bindings.signOffAsFounder[2];
    expect(s.sent(0)).toEqual({ code: '123456', action: 'packs.sign_off', target: 'sa-020', digest });
    expect(s.sent(1)).toEqual({ digest, ticket: TICKET });
    const p = server({ body: { ticket: TICKET } }, { body: { status: 'published', publishId: 'x', replayed: false } });
    expect(await p.port.publish(d, '654321')).toEqual({ ok: true });
    expect(p.calls[1].url).toBe('/v1/staff/packs/publish/sa-020');
    expect(p.sent(1)).toEqual({ digest: bindings.publish[2], ticket: TICKET });
  });
  it.each([
    [{ status: 403, body: { code: 'step_up_failed' } }, 'step_up_failed'], [{ status: 403, body: { code: 'step_up_locked' } }, 'step_up_locked'],
    [{ status: 403 }, 'PP-017'], [new Error('down'), 'unavailable'], [{ body: { ticket: 'short' } }, 'unavailable'], [{ status: 500 }, 'unavailable'],
  ] as const)('sends no act when the code buys no ticket (%o)', async (reply, code) => {
    const s = server(reply as Reply);
    expect(await s.port.publish(await draft(), '123456')).toEqual({ ok: false, code });
    expect(s.calls).toHaveLength(1);
  });
  it.each([
    [{ status: 409, body: { code: 'PP-021' } }, 'PP-021'], [{ status: 403 }, 'PP-017'], [{ status: 429 }, 'unavailable'], [{ status: 400, body: { code: 'bad_request' } }, 'PP-001'],
    // sent, and no clear answer: never "nothing was changed"
    [new Error('lost'), 'PP-041'], [{ status: 502 }, 'PP-041'], [{ body: { status: 'signed' } }, 'PP-041'], [{ body: null }, 'PP-041'],
  ] as const)('says what is known after the act was sent (%o)', async (reply, code) => {
    expect(await server({ body: { ticket: TICKET } }, reply as Reply).port.publish(await draft(), '123456')).toEqual({ ok: false, code });
  });
  it('says the draft changed when the server misses a sign-off that is on screen', async () => {
    const d = await draft();
    const missing = () => server({ body: { ticket: TICKET } }, { status: 409, body: { code: 'PP-012' } }).port;
    expect(await missing().publish(d, '123456')).toEqual({ ok: false, code: 'PP-020' });
    expect(await missing().publish({ ...d, signOffs: d.signOffs.slice(1) }, '123456')).toEqual({ ok: false, code: 'PP-012' });
  });
});

it.each(['en', 'ar'] as const)('has a sentence of its own for every code the routes can answer in %s', (l) => {
  const errors = messages[l].console.packs.errors as Record<string, string>;
  const all = Object.values(contract.refusals).flat();
  expect([...CODES].sort()).toEqual([...all].sort());
  for (const c of [...all, 'step_up_failed', 'step_up_locked']) expect(outcomeMessageKey(c, errors), c).toBe(c);
  expect(errors['PP-041']).not.toBe(errors['PP-031']);
});
