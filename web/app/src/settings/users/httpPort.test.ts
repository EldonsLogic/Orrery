// WEB-010, ADR-0159: the port reads the shape of contracts/member-routes.json, which the server's tests read too.
import { afterEach, describe, expect, it, vi } from 'vitest';
import schema from '../../../../../contracts/blueprint.schema.json';
import contract from '../../../../../contracts/member-routes.json';
import { messages } from '../../i18n';
import { createHttpMembersPort, FUNCTIONS, LIMITS, membersLive, REFUSALS, SCOPES } from './httpPort';

type Example = typeof contract.example;
const read = async (body: unknown, status = 200) => {
  const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(
    async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
  return { fetch, answer: await createHttpMembersPort({ fetch: fetch as unknown as typeof globalThis.fetch }).read() };
};
/** The contract's answer with one thing changed. */
const changed = (edit: (e: Example) => void) => {
  const copy = structuredClone(contract.example);
  edit(copy);
  return copy;
};
afterEach(() => vi.unstubAllEnvs());

describe('members port', () => {
  it('reads the answer of the contract as it is', async () => {
    const { answer } = await read(contract.example);
    const { members, invites, roles } = contract.example;
    expect(answer).toEqual({ ok: true, members, invites, roles });
  });

  it('sends the session cookie and nothing else: no company, no role, no person', async () => {
    const { fetch } = await read(contract.example);
    const list = contract.routes[0]!;
    expect(fetch.mock.calls).toHaveLength(1);
    const [url, init] = fetch.mock.calls[0]!;
    expect([url, init!.method, init!.body, init!.credentials]).toEqual([list.path, list.method, undefined, 'same-origin']);
    expect(Object.keys(init!.headers as object)).toEqual(['accept']);
  });

  it.each<[string, (e: Example) => void]>([
    ['a person without a state', (e) => void ((e.members[0] as { status: unknown }).status = 'left')],
    ['a person without a name entry', (e) => void delete (e.members[0] as { name?: unknown }).name],
    ['a name that is too long', (e) => void (e.members[0]!.name = 'x'.repeat(201))],
    ['two people with one reference', (e) => void (e.members[1]!.ref = 'm1')],
    ['nobody who is the reader', (e) => void (e.members[0]!.self = false)],
    ['two readers', (e) => void (e.members[1]!.self = true)],
    ['a role id in another form', (e) => void (e.members[0]!.roleIds = ['Owner Role'])],
    ['an invite from a person who is not on the list', (e) => void (e.invites[1]!.invitedBy = 'm9')],
    ['an invite without an end', (e) => void ((e.invites[0] as { expiresAt: unknown }).expiresAt = null)],
    ['an invite of an unknown kind', (e) => void (e.invites[0]!.kind = 'fax')],
    ['a role without an Arabic name', (e) => void ((e.roles[0]!.labels as { ar?: string }).ar = undefined)],
    ['a department the screen has no word for', (e) => void (e.roles[0]!.function = 'magic')],
    ['a scope the screen has no word for', (e) => void (e.roles[0]!.scope.type = 'galaxy')],
    ['the same role twice', (e) => void (e.roles[1]!.id = 'owner')],
    ['no roles', (e) => void (e.roles = [])],
    ['a promise that roles can be changed', (e) => void (e.canChangeRoles = true)],
  ])('refuses the whole answer for %s', async (_, edit) => {
    expect((await read(changed(edit))).answer).toEqual({ ok: false, code: 'other' });
  });

  it('counts a name in characters, as the server does, and refuses a list beyond the limits', async () => {
    const people = (n: number) => changed((e) => void (e.members = Array.from({ length: n }, (_, i) => ({ ...e.members[0]!, ref: `m${i + 1}`, self: i === 0 }))));
    expect((await read(changed((e) => void (e.members[0]!.name = '\u{1F4C4}'.repeat(200))))).answer.ok).toBe(true);
    expect((await read(people(LIMITS.members))).answer.ok).toBe(true);
    expect((await read(people(LIMITS.members + 1))).answer.ok).toBe(false);
    const wide = (places: number, held: number) => changed((e) => {
      e.roles[1]!.scope.places = Array.from({ length: places }, () => e.roles[1]!.scope.places[0]!);
      e.members[1]!.roleIds = Array.from({ length: held }, () => 'sales_rep');
    });
    expect((await read(wide(LIMITS.placesPerRole, LIMITS.rolesPerMember))).answer.ok).toBe(true);
    expect((await read(wide(LIMITS.placesPerRole + 1, 1))).answer.ok).toBe(false);
    expect((await read(wide(1, LIMITS.rolesPerMember + 1))).answer.ok).toBe(false);
  });

  it('knows the limits, the refusals, the departments and the scopes of the contracts, in both languages', () => {
    expect(LIMITS).toEqual(contract.limits);
    expect([...REFUSALS, 'MBR-003'].sort()).toEqual(Object.keys(contract.refusals).sort());
    expect(FUNCTIONS).toEqual(schema.$defs.role.properties.function.enum);
    expect(SCOPES).toEqual(schema.$defs.scope.properties.type.enum);
    for (const l of ['en', 'ar'] as const) {
      expect(Object.keys(messages[l].blueprint.function).sort()).toEqual([...FUNCTIONS].sort());
      expect(Object.keys(messages[l].blueprint.scope).sort()).toEqual([...SCOPES].sort());
    }
  });

  it('keeps the refusal of the server, and says only "other" for what it does not know', async () => {
    for (const [code, status] of Object.entries(contract.refusals).filter(([c]) => c !== 'MBR-003')) {
      expect((await read({ code }, status)).answer).toEqual({ ok: false, code });
    }
    expect((await read({ code: 'SQL-9', message: 'secret' }, 500)).answer).toEqual({ ok: false, code: 'other' });
  });

  it('is off unless the build turns it on', () => {
    expect(membersLive()).toBe(false);
    vi.stubEnv('NEXT_PUBLIC_MEMBERS_LIVE', '1');
    expect(membersLive()).toBe(true);
  });
});
