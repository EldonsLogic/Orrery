// WEB-062: the live flag, the draft fetch and the viewer on a draft fresh from the interview.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { demoToken, parseLive } from './live';
import { fetchDraft } from '../components/blueprint/LiveBlueprint';
import { buildBlueprintView } from '../blueprint/summary';
import { fixtureBlueprint } from '../blueprint/fixture';
import type { Blueprint } from '../blueprint/types';

const bearer = ['synthetic', 'demo'].join('-');
const live = { url: 'http://127.0.0.1:8766', token: bearer };
const shaped = { meta: {}, compliance: {}, company: { locale: {} } };
const reply = (status: number, body: unknown) => vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
afterEach(() => vi.unstubAllGlobals());

describe('live flag', () => {
  it('is off when unset, so the fixtures are used', () => expect(parseLive(undefined, 'x')).toBeNull());
  it('takes a loopback origin', () => expect(parseLive(live.url, live.token)).toEqual(live));
  it.each(['https://example.com', 'http://127.0.0.1.example.com', 'http://localhost:1/path', 'http://user@localhost'])(
    'stays live but sends nothing for %s',
    async (url) => {
      const bad = parseLive(url, live.token);
      expect(bad).toEqual({ url: '', token: '' });
      await expect(demoToken(bad!)).rejects.toThrow();
    },
  );
  it('refuses without a token', async () => expect(demoToken(parseLive(live.url, undefined)!)).rejects.toThrow());
});

describe('draft fetch', () => {
  it('sends the bearer token and no cookies, and passes the draft on', async () => {
    const f = reply(200, { status: 'draft', blueprint: shaped });
    vi.stubGlobal('fetch', f);
    await expect(fetchDraft(live)).resolves.toEqual({ status: 'draft', blueprint: shaped, origins: null, notCovered: 'bad' });
    expect(f.mock.calls[0]?.[0]).toBe(`${live.url}/v1/discovery/draft`);
    expect(f.mock.calls[0]?.[1]).toMatchObject({ credentials: 'omit', redirect: 'error', headers: { authorization: `Bearer ${live.token}` } });
  });
  it('shows the plan the owner approved as approved, and believes no other state', async () => {
    const meta = { buildState: 'draft' };
    vi.stubGlobal('fetch', reply(200, { status: 'draft', blueprint: { ...shaped, meta }, buildState: 'owner_approved' }));
    await expect(fetchDraft(live)).resolves.toMatchObject({ blueprint: { meta: { buildState: 'owner_approved' } } });
    vi.stubGlobal('fetch', reply(200, { status: 'draft', blueprint: { ...shaped, meta }, buildState: 'live' }));
    await expect(fetchDraft(live)).resolves.toMatchObject({ blueprint: { meta: { buildState: 'draft' } } });
  });
  it.each([401, 403, 500])('shows an error on %i and never a fixture', async (code) => {
    vi.stubGlobal('fetch', reply(code, { status: 'draft', blueprint: {} }));
    await expect(fetchDraft(live)).resolves.toEqual({ status: 'error' });
  });
  it.each([null, [], { meta: {} }, { meta: {}, compliance: {}, company: {} }, { meta: {}, compliance: {}, company: { locale: 'x' } }])(
    'shows an error for a draft of the wrong shape (%j)',
    async (blueprint) => {
      vi.stubGlobal('fetch', reply(200, { status: 'draft', blueprint }));
      await expect(fetchDraft(live)).resolves.toEqual({ status: 'error' });
    },
  );
  it('does not call out without a token', async () => {
    const f = reply(200, {});
    vi.stubGlobal('fetch', f);
    await expect(fetchDraft({ url: '', token: '' })).resolves.toEqual({ status: 'error' });
    expect(f).not.toHaveBeenCalled();
  });
});

it('draws a draft whose locale is still left to the country pack', () => {
  const draft = { ...fixtureBlueprint, company: { ...fixtureBlueprint.company, locale: {} } } as unknown as Blueprint;
  const view = buildBlueprintView(draft, { roleIds: ['owner'] }, 'ar');
  expect(view.sections.some((s) => s.id === 'settings')).toBe(true);
});

it('never prints "undefined" for a draft that states no currency', () => {
  const draft = { ...fixtureBlueprint, company: { ...fixtureBlueprint.company, locale: {} } } as unknown as Blueprint;
  for (const l of ['en', 'ar']) expect(JSON.stringify(buildBlueprintView(draft, { roleIds: ['owner'] }, l))).not.toContain('undefined');
});
