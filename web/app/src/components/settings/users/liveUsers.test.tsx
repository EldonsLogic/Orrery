// @vitest-environment jsdom
// WEB-010, ADR-0159: the screen on the real port: what the server says and nothing made up, in both languages.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import axe from 'axe-core';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { NextIntlClientProvider } from 'next-intl';
import contract from '../../../../../../contracts/member-routes.json';
import { directionOf, messages, type Locale } from '../../../i18n';
import { fixtureSession, type SessionState } from '../../../lib/session';
import { sampleMembers } from '../../../settings/users/port';
import type { MembersAnswer, MembersPort } from '../../../settings/users/httpPort';
import { SessionProvider, useSession } from '../../shell/SessionProvider';
import { UsersScreen } from './UsersScreen';
import styles from './UsersScreen.module.css';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
const as = (...roles: string[]): SessionState => ({ ...ready, claims: { ...ready.claims, roles } });
const { members, invites, roles } = contract.example;
const good = { ok: true, members, invites, roles } as unknown as MembersAnswer;
let root: Root | undefined;
afterEach(() => {
  act(() => root?.unmount());
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

let switchTo: (tenantId: string) => Promise<void>;
function Switch() {
  switchTo = useSession().switchWorkspace;
  return null;
}
async function mount(locale: Locale, live: MembersPort | undefined, session: SessionState = as('owner')) {
  await act(async () => root?.unmount());
  document.documentElement.lang = locale;
  document.documentElement.dir = directionOf(locale);
  document.title = 'Seshna';
  document.body.innerHTML = '<main></main>';
  root = createRoot(document.querySelector('main')!);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={session}>
          <Switch />
          <UsersScreen live={live} />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
  });
  return () => document.body.textContent ?? '';
}
const answers = (...list: MembersAnswer[]): MembersPort => {
  let n = 0;
  return { read: async () => list[Math.min(n++, list.length - 1)]! };
};
const violations = async () => {
  const res = await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } });
  return res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`);
};

describe.each(['ar', 'en'] as const)('users and roles on the real port (%s)', (locale) => {
  const t = messages[locale].settingsUsers;

  it('shows the people, open invites and roles of the answer, and nothing made up', async () => {
    const unnamed = { ...good, invites: [{ ...invites[0], invitedBy: null }, invites[1]] } as unknown as MembersAnswer;
    const text = await mount(locale, answers(unnamed));
    const people = [...document.querySelectorAll('section[aria-labelledby="users-people"] li')].map((li) => li.textContent!);
    expect(people).toHaveLength(3);
    expect(people[0]).toContain('Huda Sample');
    expect(people[0]).toContain(t.you);
    expect(people[0]).toContain(t.status.active);
    expect(people[1]).toContain(roles[1]!.labels[locale]);
    expect(people[1]).toContain(roles[1]!.scope.places[0]![locale]);
    expect(people[2]).toContain(t.live.noName);
    expect(people[2]).toContain(t.live.closed);
    expect(people[2]).toContain(t.noRole);
    const open = [...document.querySelectorAll('section[aria-labelledby="users-invites"] li')].map((li) => li.textContent!);
    expect(open).toHaveLength(2);
    expect(open[0]).toContain('new@example.test');
    expect(open[0]).toContain(t.live.byLeft);
    expect(open[0]).toMatch(/2030/);
    expect(open[1]).toContain('+966500000001');
    expect(open[1]).toContain('Huda Sample');
    for (const r of roles) expect(document.querySelector('section[aria-labelledby="users-roles"]')!.textContent).toContain(r.labels[locale]);
    for (const line of [t.live.left, t.live.noChange, t.live.rolesNote]) expect(text()).toContain(line);
    for (const m of sampleMembers) expect(text()).not.toContain(m.name[locale]);
    expect(text()).not.toContain(t.sample);
    expect(document.querySelectorAll('select, button')).toHaveLength(0); // nothing here can be changed
    expect(await violations()).toEqual([]);
  });

  it('shows a role the plan does not have as unknown, and says when no invite is open', async () => {
    const odd = { ...good, members: [{ ...members[0], roleIds: ['ghost_role'] }], invites: [] } as unknown as MembersAnswer;
    const text = await mount(locale, answers(odd));
    expect(text()).toContain(t.unknownRole.replace('{ids}', 'ghost_role'));
    expect(text()).toContain(t.live.noInvites);
  });

  it('leaves the decision to the server: whoever it refuses gets a plain sentence and no names', async () => {
    for (const role of ['owner', 'sales_rep']) {
      const text = await mount(locale, answers({ ok: false, code: 'MBR-001' }), as(role));
      expect(text()).toBe(t.title + t.noAccess.title + t.noAccess.body);
    }
    expect((await mount(locale, answers(good), as('sales_rep')))()).toContain('Huda Sample');
    const text = await mount(locale, answers({ ok: false, code: 'denied' }));
    expect(text()).toBe(t.title + t.live.signIn.title + t.live.signIn.body + t.live.signIn.action);
    expect(document.querySelector('a')!.getAttribute('href')).toMatch(/^\/login\/?$/);
    expect(await violations()).toEqual([]);
  });

  it('says what went wrong and reads again on request', async () => {
    for (const code of ['MBR-002', 'network', 'other', 'rate_limited']) {
      const text = await mount(locale, answers({ ok: false, code }, good));
      expect(text()).toBe(t.title + (code === 'rate_limited' ? t.live.tooMany : t.failed) + t.retry);
      await act(async () => document.querySelector('button')!.click());
      expect(text()).toContain('Huda Sample');
      expect(document.activeElement?.id).toBe('users-people');
    }
    const broken: MembersPort = { read: () => Promise.reject(new Error('boom')) };
    expect((await mount(locale, broken))()).toContain(t.failed);
  });
});

it('lets every text of the company break inside a long word, so the page never grows sideways', async () => {
  // The stylesheet's own selector, with the class names of this run.
  const css = readFileSync(join(__dirname, 'UsersScreen.module.css'), 'utf8');
  const breaks = css.match(/\n([^{}\n]+)\{ overflow-wrap: anywhere; \}/)![1]!.replace(/\.(\w+)/g, (_, name: string) => `.${styles[name]}`);
  await mount('en', answers(good));
  const typed = [...members.map((m) => m.name), ...invites.map((i) => i.address), ...roles.map((r) => r.labels.en), 'Riyadh branch'].filter((x) => x !== null);
  const all = document.createTreeWalker(document.querySelector('main')!, NodeFilter.SHOW_TEXT);
  const seen: string[] = [];
  const stuck: string[] = [];
  while (all.nextNode()) {
    const text = all.currentNode.textContent!;
    if (!typed.some((x) => text.includes(x))) continue;
    (all.currentNode.parentElement!.closest(breaks) ? seen : stuck).push(text);
  }
  expect(stuck).toEqual([]);
  expect(seen.length).toBeGreaterThan(10);
});

it('drops the people of one workspace before those of the next are read', async () => {
  let calls = 0;
  const port: MembersPort = { read: () => (calls++ ? new Promise(() => {}) : Promise.resolve(good)) };
  const text = await mount('en', port);
  expect(text()).toContain('Huda Sample');
  await act(async () => switchTo('tenant-fixture-b'));
  expect(calls).toBe(2);
  expect(text()).not.toContain('Huda Sample');
  expect(text()).toContain(messages.en.settingsUsers.loading);
});

it('asks the server only in a build that turns the port on, and then never shows sample people', async () => {
  const fetch = vi.fn(async () => new Response('{}', { status: 404 }));
  vi.stubGlobal('fetch', fetch);
  expect((await mount('en', undefined))()).toContain(sampleMembers[0]!.name.en);
  expect(fetch).not.toHaveBeenCalled();
  vi.stubEnv('NEXT_PUBLIC_MEMBERS_LIVE', '1');
  const text = await mount('en', undefined);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(text()).toContain(messages.en.settingsUsers.failed);
  expect(text()).not.toContain(sampleMembers[0]!.name.en);
});
