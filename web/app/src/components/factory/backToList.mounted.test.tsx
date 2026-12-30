// @vitest-environment jsdom
// QA-014: keyboard focus on the two staff screens. On a phone the open item replaces the list, so focus must survive the
// way in and back; a confirm prompt must not hand a held key to its confirm button.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { FIXTURE_NOW } from '../../console/fixture';
import { placeholderPort } from '../../console/port';
import type { StaffClaims } from '../../console/types';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { fixturePort, type FactoryReviewPort } from '../../factory/port';
import { FIXTURE_ME } from '../../packpublish/fixture';
import { createFakePort, type PackPublishPort } from '../../packpublish/port';
import { PackPublishScreen } from '../packpublish/PackPublishScreen';
import { FactoryScreen } from './FactoryScreen';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(() => { act(() => root?.unmount()); document.body.innerHTML = ''; root = null; });

const claims: StaffClaims = { realm: 'staff', staffId: 'staff-fixture-1', roles: ['owner'], mfaSatisfied: true, sessionVersion: 1 };
async function mount(node: ReactElement, locale: Locale) {
  const host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root!.render(
    <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
      <ConsoleProvider claims={claims} currentSessionVersion={1} assumeAudited now={FIXTURE_NOW}>{node}</ConsoleProvider>
    </NextIntlClientProvider>,
  ));
}
const rows = () => [...document.querySelectorAll<HTMLButtonElement>('ul button')];
const press = (el: HTMLElement) => act(async () => { el.focus(); el.click(); });
const button = (label: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === label)!;

describe.each(['en', 'ar'] as const)('list and detail focus (%s)', (l) => {
  it.each([
    ['component requests', <FactoryScreen key="f" />, messages[l].console.factory.detail.back],
    ['pack publishing', <PackPublishScreen key="p" />, messages[l].console.packs.detail.back],
  ])('%s: opening focuses Back, and Back returns to the row', async (_, node, back) => {
    await mount(node, l);
    const row = rows()[1]!;
    await press(row);
    expect(document.activeElement).toBe(button(back));
    await press(button(back));
    expect(document.activeElement).toBe(row);
  });

  it('goes to the title when the row has left the list', async () => {
    await mount(<FactoryScreen />, l);
    const row = rows()[0]!;
    await press(row);
    const filter = document.querySelector('select')!;
    // the first status that leaves the open request out of the list
    for (const option of [...filter.options].slice(1)) {
      await act(async () => {
        filter.value = option.value;
        filter.dispatchEvent(new Event('change', { bubbles: true }));
      });
      if (!row.isConnected) break;
    }
    expect(row.isConnected).toBe(false);
    await press(button(messages[l].console.factory.detail.back));
    expect(document.activeElement).toBe(document.querySelector('h1'));
  });

  // `later` answers every list call after the first; by default it never comes, so the used button is still there when the answer lands
  const listOnce = <T,>(first: () => Promise<T>, later: () => Promise<T>) => { let n = 0; return () => (n++ === 0 ? first() : later()); };
  const never = () => new Promise<never>(() => {});
  const requests = (wait: Promise<void>, later: FactoryReviewPort['list'] = never) =>
    <FactoryScreen port={{ list: listOnce(fixturePort.list, later), act: async () => { await wait; return { ok: true }; } }} />;
  const packs = (wait: Promise<void>, later: PackPublishPort['list'] = never) => {
    const port = createFakePort();
    return <PackPublishScreen port={{ ...port, list: listOnce(port.list, later), signOff: async (...asked) => { await wait; return port.signOff(...asked); } }} />;
  };
  const down = async () => ({ ok: false as const, code: 'unavailable' });
  describe.each([
    ['component requests', requests, 'h3[tabindex="-1"]', async () => ({ ok: true as const, minTenants: 2, requests: [] }), messages[l].console.factory],
    ['pack publishing', packs, 'h2[tabindex="-1"]', async () => ({ ok: true as const, me: FIXTURE_ME, drafts: [] }), messages[l].console.packs],
  ] as const)('%s: an accepted decision', (_, screen, heading, empty, words) => {
    const decide = async (later?: () => Promise<never>) => {
      let answer!: () => void;
      await mount(screen(new Promise<void>((r) => { answer = r; }), later), l);
      await press(rows()[0]!);
      await press(document.querySelector<HTMLElement>('section section button:not(:disabled)')!);
      await press(document.querySelector<HTMLElement>('[data-testid="step-up"] button, [data-testid="confirm"] button')!);
      return () => act(async () => answer());
    };
    it('moves focus to the heading', async () => {
      await (await decide())();
      expect(document.activeElement).toBe(document.querySelector(heading));
    });
    it('leaves focus where the person moved it meanwhile', async () => {
      const answer = await decide();
      act(() => rows()[1]!.focus());
      await answer();
      expect(document.activeElement).toBe(rows()[1]);
    });
    it('moves focus to the title when the item is no longer listed', async () => {
      await (await decide(empty as () => Promise<never>))();
      expect(document.activeElement).toBe(document.querySelector('h1'));
    });
    it('keeps focus through a failed reload and "try again", and Back still finds the row', async () => {
      let up = false;
      const all = screen === requests ? fixturePort.list : createFakePort().list;
      await (await decide((async () => (up ? all() : down())) as () => Promise<never>))();
      expect(document.activeElement).toBe(document.querySelector('h1'));
      up = true;
      await press(button(words.error.retry));
      expect(document.activeElement).toBe(button(words.detail.back));
      await press(button(words.detail.back));
      expect(document.activeElement).toBe(rows()[0]);
    });
  });
});

/** One Enter keydown as a browser handles it: a focused button that does not cancel the key is clicked, on repeats too. */
const enter = (repeat = false) => act(async () => {
  const el = document.activeElement as HTMLElement;
  const free = el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true }));
  if (free && el instanceof HTMLButtonElement) el.click();
});

describe.each(['en', 'ar'] as const)('a held Enter key on a decision button (%s)', (l) => {
  const words = messages[l].console;
  const sent = vi.fn(async () => ({ ok: true as const }));
  const signer = () => ({ ...createFakePort({ staffId: 'staff-sample-fnd-2', roles: ['founder'] }), signOff: sent, publish: sent });
  it.each([
    ['a request decision', () => <FactoryScreen port={{ list: fixturePort.list, act: sent }} />, 0,
      () => document.querySelector<HTMLElement>('section section button:not(:disabled)')!, words.factory.stepUp.title, words.factory.stepUp.confirm],
    ['a pack sign-off', () => <PackPublishScreen port={{ ...createFakePort(), signOff: sent }} />, 0,
      () => document.querySelector<HTMLElement>('li[data-done="false"] button:not(:disabled)')!, words.packs.stepUp.title, words.packs.stepUp.confirm],
    ['a pack publish', () => <PackPublishScreen port={signer()} />, 1,
      () => button(words.packs.publish), words.packs.publishConfirm.title, words.packs.publishConfirm.confirm],
  ])('%s: opens the prompt and sends nothing', async (_, screen, row, trigger, title, confirm) => {
    sent.mockClear();
    await mount(screen(), l);
    await press(rows()[row]!);
    act(() => trigger().focus());
    await enter();
    for (let i = 0; i < 3; i += 1) await enter(true);
    expect(sent).not.toHaveBeenCalled();
    // focus is on the prompt itself, and a screen reader hears its title
    const prompt = document.activeElement!;
    expect(prompt.getAttribute('role')).toBe('dialog');
    expect(document.getElementById(prompt.getAttribute('aria-labelledby')!)!.textContent).toBe(title);
    expect(document.getElementById(prompt.getAttribute('aria-describedby')!)!.textContent).toBeTruthy();
    // control: a new press on the confirm button does send
    act(() => button(confirm).focus());
    await enter();
    expect(sent).toHaveBeenCalledTimes(1);
  });
});

describe.each(['en', 'ar'] as const)('the lists of a component request (%s)', (l) => {
  const m = messages[l].console.factory;
  const field = { entity: 'Visit', name: 'visit_date', type: 'date', required: true };
  /** The request with a draft, opened on a screen narrower than its table of fields. */
  const open = async (fields: unknown[]) => {
    const all = await fixturePort.list();
    if (!all.ok) throw new Error('no fixture');
    const r = all.requests.find((x) => x.id === 'CR-0a1b2c3d4e5f6071')!;
    const one = { ...r, draft: { ...r.draft, spec: { ...r.draft!.spec, fields } } } as unknown as typeof r;
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(600);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(300);
    await mount(<FactoryScreen port={{ ...fixturePort, list: async () => ({ ...all, requests: [one] }) }} />, l);
    await press(rows()[0]!);
    return document.querySelector('table')!;
  };
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('gives the draft fields a named box that scrolls by keyboard', async () => {
    const table = await open([field]);
    const box = table.parentElement!;
    expect([box.getAttribute('role'), box.getAttribute('tabindex')]).toEqual(['region', '0']);
    expect(document.getElementById(box.getAttribute('aria-labelledby')!)!.textContent).toBe(m.draft.fields);
    expect(table.querySelector('tbody th[scope="row"]')!.textContent).toBe('visit_date');
  });
  it('says so when the draft has no fields', async () => {
    expect((await open([])).querySelector('tbody')!.textContent).toBe(m.none);
  });
  it('announces the requests and the history as lists, although they show no marks', async () => {
    await open([field]);
    for (const list of [`ul[aria-label="${m.list.caption}"]`, 'section > ol']) expect(document.querySelector(list)!.getAttribute('role'), list).toBe('list');
  });
});

describe.each(['en', 'ar'] as const)('component requests with nothing to show (%s)', (l) => {
  const m = messages[l].console.factory;
  const text = () => document.body.textContent!;
  const has = () => [m.sampleNote, m.serverNote, m.detail.pick].map((s) => text().includes(s));
  const show = (list: FactoryReviewPort['list']) => mount(<FactoryScreen port={{ ...fixturePort, list }} />, l);
  it('speaks of the requests and their buttons only when there are some', async () => {
    await show(fixturePort.list);
    expect(has()).toEqual([true, true, true]);
    act(() => root!.unmount());
    await show(async () => ({ ok: false, code: 'unavailable' }));
    expect(text()).toContain(m.error.title);
    expect(has()).toEqual([false, false, false]);
    act(() => root!.unmount());
    await show(async () => ({ ok: true, minTenants: 2, requests: [] }));
    expect(text()).toContain(m.list.none);
    expect(text()).not.toContain(m.list.empty);
    expect(document.querySelector('select')).toBeNull(); // nothing to filter
    expect(has()).toEqual([false, false, false]);
  });
  it('blames the filter only when the filter hides the requests', async () => {
    const one = (await fixturePort.list() as { requests: ReadonlyArray<{ status: string }> }).requests.filter((r) => r.status === 'approved').slice(0, 1);
    await show(async () => ({ ok: true, minTenants: 2, requests: one as never }));
    const filter = document.querySelector('select')!;
    await act(async () => { filter.value = 'rejected'; filter.dispatchEvent(new Event('change', { bubbles: true })); });
    expect(rows()).toHaveLength(0);
    expect(text()).toContain(m.list.empty);
    expect(text()).not.toContain(m.list.none);
  });
  it('keeps the page title without access and while the view is not recorded', async () => {
    for (const [who, audited, said] of [[{ ...claims, roles: ['support'] }, true, m.noAccess.title], [claims, false, messages[l].console.viewAudit.failedTitle]] as const) {
      const port = { ...placeholderPort, auditView: async () => { throw new Error('down'); } };
      await mount(<ConsoleProvider claims={who} currentSessionVersion={1} assumeAudited={audited} now={FIXTURE_NOW} port={port}><FactoryScreen /></ConsoleProvider>, l);
      expect(document.querySelector('h1')!.textContent).toBe(m.title);
      expect(text()).toContain(said);
      expect(rows()).toHaveLength(0);
      act(() => root!.unmount());
    }
  });
});

describe.each(['en', 'ar'] as const)('BPL-017: what a decision sends (%s)', (l) => {
  const m = messages[l].console.factory;
  const open = async (id: string) => {
    const sent = vi.fn(async () => ({ ok: true as const }));
    await mount(<FactoryScreen port={{ list: fixturePort.list, act: sent }} />, l);
    await press(rows().find((r) => r.textContent?.includes(id))!);
    return sent;
  };
  it('an approval says the reasons are above and carries the warnings the person was shown', async () => {
    const sent = await open('CR-a1526a7b8c9daeb0');
    await press(button(m.actions.approve));
    expect(document.querySelector('[data-testid="step-up"]')!.textContent).toContain(m.actions.approveAnyway);
    await press(button(m.stepUp.confirm));
    expect(sent).toHaveBeenCalledWith({ requestId: 'CR-a1526a7b8c9daeb0', action: 'approve', seen: 'fixture-seen-warning' });
  });
  it('a withdrawal carries its reason', async () => {
    const sent = await open('CR-718293041526a7b8');
    await press(button(m.actions.withdraw));
    expect(document.querySelector('[data-testid="step-up"]')!.textContent).not.toContain(m.actions.approveAnyway);
    await press(button(m.stepUp.confirm));
    expect(sent).toHaveBeenCalledWith({ requestId: 'CR-718293041526a7b8', action: 'withdraw', reason: 'mistake' });
  });
  it('a withdrawn request can be opened again', async () => {
    const sent = await open('CR-b26a7b8c9daeb0c1');
    await press(button(m.actions.reopen));
    await press(button(m.stepUp.confirm));
    expect(sent).toHaveBeenCalledWith({ requestId: 'CR-b26a7b8c9daeb0c1', action: 'reopen' });
  });
});
