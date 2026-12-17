// @vitest-environment jsdom
// OPR-027: unread count and "mark all as read" on the notification list, driven through the fake feed.
import { afterEach, describe, expect, it } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { SessionProvider } from '../components/shell/SessionProvider';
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
});
