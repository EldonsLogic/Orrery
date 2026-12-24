// @vitest-environment jsdom
// QA-014: on a phone the open item replaces the list, so both staff screens must keep keyboard focus on the way in and back.
import { afterEach, describe, expect, it } from 'vitest';
import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages, type Locale } from '../../i18n';
import { FIXTURE_NOW } from '../../console/fixture';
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
    return <PackPublishScreen port={{ ...port, list: listOnce(port.list, later), signOff: async (id, role) => { await wait; return port.signOff(id, role); } }} />;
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
