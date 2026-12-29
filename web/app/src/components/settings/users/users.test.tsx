// @vitest-environment jsdom
// WEB-010: the users and roles screen, mounted in the browser DOM: states, access, rights in plain words, no writes, axe.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import axe from 'axe-core';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { NextIntlClientProvider } from 'next-intl';
import { directionOf, messages, type Locale } from '../../../i18n';
import { fixtureBlueprint } from '../../../blueprint/fixture';
import recordsBlueprint from '../../../records/fixture/blueprint.json';
import toolSet from '../../../records/fixture/tools.json';
import { fixtureSession, type SessionState } from '../../../lib/session';
import { createFakeUsersPort, sampleMembers, type UsersPort } from '../../../settings/users/port';
import { rightsOf } from '../../../settings/users/rights';
import { SessionProvider } from '../../shell/SessionProvider';
import { UsersScreen } from './UsersScreen';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const ready = fixtureSession as Extract<SessionState, { status: 'ready' }>;
const as = (...roles: string[]): SessionState => ({ ...ready, claims: { ...ready.claims, roles } });
let root: Root | undefined;
afterEach(() => act(() => root?.unmount()));

async function mount(locale: Locale = 'en', port: UsersPort = createFakeUsersPort(), session: SessionState = as('owner')) {
  await act(async () => root?.unmount());
  document.documentElement.lang = locale;
  document.documentElement.dir = directionOf(locale);
  document.title = 'Seshna';
  document.body.innerHTML = '<main></main>';
  root = createRoot(document.querySelector('main')!);
  const portFor = vi.fn(() => port);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={session}>
          <UsersScreen portFor={portFor} />
        </SessionProvider>
      </NextIntlClientProvider>,
    );
  });
  return { portFor, text: () => document.body.textContent ?? '' };
}
const violations = async () => {
  const res = await axe.run(document.body, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }, rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } });
  return res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`);
};
const card = (role: string) => document.getElementById(`role-${role}`)!.textContent ?? '';

describe.each(['ar', 'en'] as const)('users and roles screen (%s)', (locale) => {
  const t = messages[locale].settingsUsers;

  it('lists every sample person and every Blueprint role, axe clean', async () => {
    const { text } = await mount(locale);
    for (const m of sampleMembers) expect(text()).toContain(m.name[locale]);
    for (const r of fixtureBlueprint.roles) expect(card(r.id)).toContain(r.labels[locale]);
    expect(text()).toContain(t.sample);
    expect(text()).not.toMatch(new RegExp(['fra' + 'ppe', 'ERP' + 'Next'].join('|'), 'i'));
    if (locale === 'ar') expect(text()).not.toContain(messages.en.settingsUsers.title);
    expect(await violations()).toEqual([]);
  });

  it('a person without the right gets no port, no names, no roles and no counts', async () => {
    for (const role of ['accountant', 'sales_rep', 'general_manager', 'nobody']) {
      const { portFor, text } = await mount(locale, createFakeUsersPort(), as(role));
      expect(portFor).not.toHaveBeenCalled();
      expect(text()).toBe(t.title + t.noAccess.title + t.noAccess.body);
    }
    expect(await violations()).toEqual([]);
  });

  it('shows loading, then empty with the roles still explained', async () => {
    const never: UsersPort = { load: () => new Promise(() => {}) };
    expect((await mount(locale, never)).text()).toContain(t.loading);
    const { text } = await mount(locale, createFakeUsersPort([]));
    expect(text()).toContain(t.empty.title);
    expect(card('owner')).toContain(t.nobody);
    expect(await violations()).toEqual([]);
  });

  it('a failed read shows an error and nothing else, and retry loads', async () => {
    let calls = 0;
    const flaky: UsersPort = { load: () => (calls++ ? createFakeUsersPort().load() : Promise.reject(new Error('down'))) };
    const { text } = await mount(locale, flaky);
    expect(text()).toContain(t.failed);
    expect(document.querySelector('[id^="role-"]')).toBeNull();
    expect(await violations()).toEqual([]);
    await act(async () => document.querySelector('button')!.click());
    expect(text()).toContain(sampleMembers[0]!.name[locale]);
  });

  it('a role change says it saves nothing before the click, previews, and changes nothing', async () => {
    const port = createFakeUsersPort();
    await mount(locale, port);
    const button = document.querySelector<HTMLButtonElement>('button[aria-expanded]')!;
    expect(button.textContent).toBe(t.change.open);
    const before = document.querySelector('li')!.querySelector('dl')!.textContent;
    await act(async () => button.click());
    const select = document.querySelector('select')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(select, 'warehouse_keeper');
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    const panel = document.getElementById(button.getAttribute('aria-controls')!)!;
    expect(panel.textContent).toContain(t.change.unsaved);
    expect(panel.querySelector('a')!.getAttribute('href')).toBe('#role-warehouse_keeper');
    expect(document.querySelector('li')!.querySelector('dl')!.textContent).toBe(before);
    expect(await port.load()).toEqual(sampleMembers);
    expect(await violations()).toEqual([]);
  });
});

describe('what the screen says', () => {
  const t = messages.en.settingsUsers;
  const li = (name: string) => [...document.querySelectorAll('li')].find((l) => l.querySelector('h3')?.textContent === name)!;
  const terms = (name: string) => [...li(name).querySelectorAll('dt')].map((d) => d.textContent);
  async function preview(name: string, to?: string) {
    await act(async () => li(name).querySelector<HTMLButtonElement>('button[aria-expanded]')!.click());
    const select = li(name).querySelector('select')!;
    if (to) {
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(select, to);
        select.dispatchEvent(new Event('change', { bubbles: true }));
      });
    }
    return select;
  }

  it('the person with two roles holds two company-wide roles', () => {
    expect(sampleMembers[4]!.roleIds).toEqual(['accountant', 'general_manager']);
  });

  it('gives the owner no department and a person without a role neither department nor scope', async () => {
    const bare = { id: 'x', name: { en: 'No Role', ar: 'بلا دور' }, roleIds: [], status: 'invited' as const };
    await mount('en', createFakeUsersPort([...sampleMembers, bare]));
    expect(terms('Sample Person')).toEqual([t.role, t.where]);
    expect(terms('No Role')).toEqual([t.role]);
    expect(terms('Sample Manager')).toEqual([t.role, t.department, t.where]);
  });

  it('tells a person nobody changes their own role, and only them', async () => {
    await mount('en');
    await preview('Sample Person');
    await preview('Sample Manager');
    expect(li('Sample Person').textContent).toContain(t.change.self);
    expect(li('Sample Manager').textContent).not.toContain(t.change.self);
  });

  it('offers only other roles, says what the new one replaces, and ties the warning to the list', async () => {
    await mount('en');
    const select = await preview('Sample Accountant', 'sales_rep');
    expect([...select.options].map((o) => o.value)).not.toContain('accountant');
    expect([...select.options].map((o) => o.value)).not.toContain('general_manager');
    expect(li('Sample Accountant').querySelector('[role="status"]')!.textContent).toContain('instead of General manager and Accountant');
    expect(document.getElementById(select.getAttribute('aria-describedby')!)!.textContent).toBe(t.change.unsaved);
  });

  it.each(['ar', 'en'] as const)('says the owner also approves above the limit (%s)', async (locale) => {
    await mount(locale);
    const u = messages[locale].settingsUsers;
    expect(document.querySelector('#role-accountant [data-group="alone"]')!.textContent).toContain(u.posts + u.aboveLimit);
  });

  it('gives no posting line to a role that reads a posting record but cannot submit it', async () => {
    await mount('en');
    expect(card('owner')).not.toContain(t.posts);
    expect(card('owner')).not.toContain(t.aboveLimit);
  });

  it('warns when the last active administrator would move to another role, and only then', async () => {
    const [boss, seller] = [sampleMembers[0]!, sampleMembers[2]!];
    const other = { ...boss, id: 'boss-2', name: { en: 'Other Boss', ar: 'مالك آخر' } };
    await mount('en', createFakeUsersPort([other, seller, { ...boss, id: 'gone', status: 'suspended' }]));
    await preview('Other Boss', 'sales_rep');
    expect(li('Other Boss').querySelector('[role="status"]')!.textContent).toContain(t.change.lastAdmin);
    await mount('en', createFakeUsersPort([other, { ...boss, id: 'b3', name: { en: 'Third Boss', ar: 'ثالث' } }, seller]));
    await preview('Other Boss', 'sales_rep');
    await preview('Sample Seller', 'accountant');
    expect(document.body.textContent).not.toContain(t.change.lastAdmin);
  });

  it('says a role change needs a second owner or administrator', async () => {
    await mount('en');
    await preview('Sample Manager');
    expect(li('Sample Manager').textContent).toContain(t.change.second);
  });

  it.each(['ar', 'en'] as const)('shows a suspended person and unknown roles as they are (%s)', async (locale) => {
    const u = messages[locale].settingsUsers;
    const odd = { id: 'x', name: { en: 'Odd', ar: 'Odd' }, roleIds: ['ghost'], status: 'suspended' as const };
    await mount(locale, createFakeUsersPort([odd]));
    const text = li('Odd').textContent!;
    expect(text).toContain(u.status.suspended);
    expect(text).toContain(u.unknownRole.replace('{ids}', 'ghost'));
    expect(text).not.toContain(u.noRole);
    expect(await violations()).toEqual([]);
  });

  it('keeps one key per line when two steps read the same', async () => {
    const flow = fixtureBlueprint.workflows!.find((w) => w.entity === 'sales_order')!;
    const moves = flow.transitions as unknown[];
    const errors = vi.spyOn(console, 'error');
    // The tool set knows the copy too, so both lines sit in one entry, "on their own".
    const facts = toolSet.tools.find((x) => x.name === 'sales_order.transition')!.transitions as unknown[];
    facts.push({ id: 'deliver_again', risk_class: 'R1' });
    moves.push({ ...flow.transitions.find((x) => x.id === 'deliver')!, id: 'deliver_again' });
    try {
      await mount('en');
      expect(errors.mock.calls.flat().join(' ')).not.toMatch(/same key/);
    } finally {
      moves.pop();
      facts.pop();
      errors.mockRestore();
    }
  });

  it('gives issuing a tax invoice its own line, names the status of a step, and lists no locked field without a right to change', async () => {
    await mount('en');
    const alone = document.querySelector('#role-accountant [data-group="alone"]')!.textContent;
    expect(alone).toContain(t.posts);
    expect(alone).not.toContain('send on');
    expect(card('sales_rep')).toContain('Step “Cancel”, when the status is Draft.');
    expect(document.querySelector('#role-warehouse_keeper [data-group="see"]')!.textContent).not.toContain('Cannot change');
    expect(document.getElementById('role-owner')!.tabIndex).toBe(-1);
  });

  it('keeps the keyboard on the page after a retry', async () => {
    let calls = 0;
    await mount('en', { load: () => (calls++ ? createFakeUsersPort().load() : Promise.reject(new Error('down'))) });
    await act(async () => document.querySelector('button')!.click());
    expect(document.activeElement?.id).toBe('users-people');
  });
});

describe('rights in plain words', () => {
  it('splits what a sales rep does alone from what waits for the owner', async () => {
    await mount('en');
    const alone = document.querySelector('#role-sales_rep [data-group="alone"]')!.textContent;
    const approval = document.querySelector('#role-sales_rep [data-group="approval"]')!.textContent;
    expect(alone).toContain('Confirm');
    expect(alone).toContain('less than SAR 50,000');
    expect(alone).not.toContain('Send for approval');
    expect(approval).toContain('Send for approval');
    expect(approval).toContain('SAR 50,000 or more');
    expect(approval).toContain('Owner must approve');
    expect(card('sales_rep')).toContain('Credit limit');
  });
  it('sets the currency of a limit after the figure in Arabic', async () => {
    await mount('ar');
    expect(card('sales_rep')).toContain('أقل من 50,000 SAR');
  });

  it('cancelling a tax invoice is never something one person does alone', () => {
    const r = rightsOf(fixtureBlueprint, 'accountant');
    expect(r.alone.find((a) => a.entity === 'sales_invoice')!.actions).not.toContain('cancel');
    expect(r.approval).toMatchObject([{ entity: 'sales_invoice', action: 'cancel', approvers: [], selfApproval: false }]);
  });

  it('a rule on an entity without steps takes the action out of "on their own"', () => {
    const bp = { ...fixtureBlueprint, approvals: [{ id: 'r', labels: {}, appliesTo: { entity: 'sales_invoice', action: 'submit' }, steps: [{ order: 1, approverRole: 'owner' }] }] };
    const r = rightsOf(bp, 'accountant');
    expect(r.alone.find((a) => a.entity === 'sales_invoice')!.actions).not.toContain('submit');
    expect(r.approval).toContainEqual(expect.objectContaining({ entity: 'sales_invoice', action: 'submit', approvers: ['owner'] }));
  });

  it('an unknown role has no rights', () => {
    expect(rightsOf(fixtureBlueprint, 'nobody')).toEqual({ see: [], alone: [], approval: [] });
  });

  // The record screens read their own trimmed fixtures. Where the two share a role they must agree.
  it('agrees with the record screens fixtures, apart from the role they do not carry', () => {
    const shared = recordsBlueprint.roles.map((r) => r.id);
    expect(fixtureBlueprint.roles.map((r) => r.id).filter((id) => !shared.includes(id))).toEqual(['general_manager']);
    for (const role of recordsBlueprint.roles) {
      expect(fixtureBlueprint.roles.find((r) => r.id === role.id)).toMatchObject({ labels: role.labels, scope: role.scope });
      const readable = toolSet.tools.filter((x) => x.name === `${x.entity}.get` && x.requires.roles.includes(role.id)).map((x) => x.entity);
      expect(rightsOf(fixtureBlueprint, role.id).see.map((s) => s.entity).sort()).toEqual(readable.sort());
    }
  });
});
