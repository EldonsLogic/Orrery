// @vitest-environment jsdom
// OPR-027: unread count and "mark all as read" on the notification list, driven through the fake feed.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { SessionProvider } from '../components/shell/SessionProvider';
import { UpdatesView } from './UpdatesView';
import type { UpdatesState } from './client';
import { createFakeFeed, note, started } from './fake';
import { LiveUpdates } from './LiveUpdates';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
});

const mount = (locale: keyof typeof messages = 'en') => {
  const feed = createFakeFeed();
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider>
          <LiveUpdates port={feed} />
        </SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
  return feed;
};
const unreadBadge = () => host!.querySelector('[data-testid="unread-count"]');
const markRead = () => [...host!.querySelectorAll('button')].find((b) => b.textContent === messages.en.notifications.markRead);

describe('unread count', () => {
  it('shows no count and no button before anything arrives', () => {
    mount();
    expect(unreadBadge()).toBeNull();
    expect(markRead()).toBeUndefined();
  });
  it('counts new items, announces the count as text and clears on mark all read', () => {
    const feed = mount();
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
      feed.emit(note('n2', 'c1.b'));
    });
    expect(unreadBadge()?.textContent).toBe('2 unread');
    act(() => markRead()!.click());
    expect(unreadBadge()).toBeNull();
    expect(markRead()).toBeUndefined();
    act(() => feed.emit(note('n3', 'c1.c')));
    expect(unreadBadge()?.textContent).toBe('1 unread');
  });
  it('counts an item that arrives again after it was read', () => {
    const feed = mount();
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
    });
    act(() => markRead()!.click());
    act(() => feed.emit(note('n1', 'c1.b', { kind: 'item_updated' })));
    expect(unreadBadge()?.textContent).toBe('1 unread');
  });
  it('reads in Arabic with the Arabic plural form', () => {
    const feed = mount('ar');
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
      feed.emit(note('n2', 'c1.b'));
    });
    expect(unreadBadge()?.textContent).toBe('إشعاران غير مقروءين');
  });
  it.each([
    [1, 'إشعار واحد غير مقروء'],
    [2, 'إشعاران غير مقروءين'],
    [3, '3 إشعارات غير مقروءة'],
    [11, '11 إشعارًا غير مقروء'],
    [100, '100 إشعار غير مقروء'],
  ])('uses the Arabic plural form for %i', (count, text) => {
    const feed = mount('ar');
    act(() => {
      feed.emit(started());
      for (let i = 0; i < count; i += 1) feed.emit(note(`n${i}`, `c1.${i}`));
    });
    expect(unreadBadge()?.textContent).toBe(text);
  });
  it('moves focus to the list heading and announces the result after mark all read', () => {
    const feed = mount();
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
    });
    const status = () => host!.querySelectorAll('[role="status"]')[0]?.textContent;
    expect(status()).toContain(messages.en.notifications.titles.board.item_created);
    act(() => markRead()!.focus());
    act(() => markRead()!.click());
    const heading = host!.querySelector('h2');
    expect(document.activeElement).toBe(heading);
    expect(status()).toBe(messages.en.notifications.allRead);
  });
  it('announces the result in Arabic', () => {
    const feed = mount('ar');
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
    });
    act(() => [...host!.querySelectorAll('button')].find((b) => b.textContent === messages.ar.notifications.markRead)!.click());
    expect(host!.querySelectorAll('[role="status"]')[0]?.textContent).toBe(messages.ar.notifications.allRead);
  });
  it('formats the badge count with the numbering system', () => {
    const state = { status: 'live', items: [1, 2].map((i) => ({ ...note(`n${i}`, `c1.${i}`).value })) } as unknown as UpdatesState;
    host = document.createElement('div');
    document.body.append(host);
    root = createRoot(host);
    act(() =>
      root!.render(
        <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
          <UpdatesView state={state} onRetry={() => {}} numberingSystem="arab" />
        </NextIntlClientProvider>,
      ),
    );
    expect(unreadBadge()?.textContent).toBe('\u0662 unread');
  });
});
