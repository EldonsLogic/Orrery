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
});
