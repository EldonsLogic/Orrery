// @vitest-environment jsdom
// OPR-027: the notification list mounted on the home page, driven through its port.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { SessionProvider } from '../components/shell/SessionProvider';
import type { SessionState } from '../lib/session';
import type { UpdatesRequest } from './client';
import { createFakeFeed, note, started } from './fake';
import { LiveUpdates, RESUME_MS } from './LiveUpdates';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.useRealTimers();
});

const mount = (feed: ReturnType<typeof createFakeFeed>, initial?: SessionState) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root!.render(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <SessionProvider initial={initial}>
          <LiveUpdates port={feed} />
        </SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
};

describe('LiveUpdates', () => {
  it('opens one stream for all surfaces, shows items, and closes it on unmount', () => {
    const feed = createFakeFeed();
    mount(feed);
    expect(feed.requests).toEqual<UpdatesRequest[]>([{ surfaces: ['board', 'inbox', 'hr'] }]);
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a', { params: { name: '<img src=x onerror=alert(1)>' } }));
    });
    expect(host!.textContent).toContain('<img src=x onerror=alert(1)>');
    expect(host!.querySelector('img')).toBeNull();
    act(() => root!.unmount());
    root = null;
    expect(feed.closed).toBeGreaterThan(0);
  });

  it('reopens a normally ended stream from its cursor after a pause', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
      feed.end('finished');
    });
    expect(feed.requests).toHaveLength(1);
    act(() => vi.advanceTimersByTime(RESUME_MS));
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr'], cursor: 'c1.a' });
  });

  it('opens nothing without a signed-in session', () => {
    const feed = createFakeFeed();
    mount(feed, { status: 'signedOut' });
    expect(feed.requests).toEqual([]);
    expect(host!.textContent).toBe('');
  });
});
