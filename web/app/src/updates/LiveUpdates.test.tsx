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
import { useSession } from '../components/shell/SessionProvider';
import { createFakeFeed, note, ping, started } from './fake';
import { LiveUpdates, MAX_RESUME_MS, RESUME_MS } from './LiveUpdates';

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

let switchTo: ((tenantId: string) => Promise<void>) | null = null;
function Switcher() {
  switchTo = useSession().switchWorkspace;
  return null;
}

const mount = (feed: ReturnType<typeof createFakeFeed>, initial?: SessionState) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root!.render(
      <NextIntlClientProvider locale="en" messages={messages.en} timeZone="UTC">
        <SessionProvider initial={initial}>
          <Switcher />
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

  it('a workspace switch closes the old stream, drops what it showed and opens a new one with no cursor', async () => {
    const feed = createFakeFeed();
    mount(feed);
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a', { params: { name: 'Tenant A item' } }));
    });
    expect(host!.textContent).toContain('Tenant A item');
    const closedBefore = feed.closed;
    await act(async () => {
      await switchTo!('tenant-fixture-b');
    });
    expect(feed.closed).toBeGreaterThan(closedBefore);
    expect(host!.textContent).not.toContain('Tenant A item');
    expect(feed.requests.at(-1)).toEqual({ surfaces: ['board', 'inbox', 'hr'] });
    act(() => feed.emit(note('n2', 'c1.b', { params: { name: 'Late tenant A frame' } })));
    expect(host!.textContent).not.toContain('Late tenant A frame'); // the new stream has not started
  });

  it('backs off while streams end with nothing received, and resets once something arrives', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    const endEmpty = () => act(() => {
      feed.emit(started());
      feed.end('finished');
    });
    endEmpty();
    act(() => vi.advanceTimersByTime(RESUME_MS * 2 - 1));
    expect(feed.requests).toHaveLength(1); // nothing arrived: 6 s, not 3 s
    act(() => vi.advanceTimersByTime(1));
    expect(feed.requests).toHaveLength(2);
    endEmpty();
    act(() => vi.advanceTimersByTime(RESUME_MS * 4));
    expect(feed.requests).toHaveLength(3);
    for (let i = 0; i < 6; i++) {
      endEmpty();
      act(() => vi.advanceTimersByTime(MAX_RESUME_MS));
    }
    expect(feed.requests).toHaveLength(9); // capped at the maximum, never stops
    act(() => {
      feed.emit(started());
      feed.emit(ping('c1.p'));
      feed.end('finished');
    });
    act(() => vi.advanceTimersByTime(RESUME_MS));
    expect(feed.requests).toHaveLength(10);
  });

  it('a hidden tab does not reopen until it is shown again', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    act(() => {
      feed.emit(started());
      feed.emit(ping('c1.p'));
      feed.end('finished');
    });
    act(() => vi.advanceTimersByTime(MAX_RESUME_MS * 2));
    expect(feed.requests).toHaveLength(1);
    hidden.mockReturnValue(false);
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    expect(feed.requests).toHaveLength(2);
    hidden.mockRestore();
  });
});
