// @vitest-environment jsdom
// OPR-027: the notification list mounted on the home page, driven through its port.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { NextIntlClientProvider } from 'next-intl';
import { messages } from '../i18n';
import { SessionProvider } from '../components/shell/SessionProvider';
import { fixtureSession, type SessionClaims, type SessionState, type SwitchWorkspaceHandler } from '../lib/session';
import { HEALTHY_MS, type UpdatesPort, type UpdatesRequest } from './client';
import { useSession } from '../components/shell/SessionProvider';
import { createFakeFeed, note, ping, started } from './fake';
import { LiveUpdates, MAX_RESUME_MS, RESUME_MS, WARN_AFTER } from './LiveUpdates';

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

const mount = (
  feed: ReturnType<typeof createFakeFeed> | undefined,
  initial?: SessionState,
  locale: keyof typeof messages = 'en',
  onSwitch?: SwitchWorkspaceHandler,
) => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  act(() =>
    root!.render(
      <NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">
        <SessionProvider initial={initial} onSwitch={onSwitch}>
          <Switcher />
          <LiveUpdates port={feed} />
        </SessionProvider>
      </NextIntlClientProvider>,
    ),
  );
};

const streamReply = () =>
  vi.fn(async () => new Response(new ReadableStream({ start() {} }), { status: 200, headers: { 'content-type': 'text/event-stream' } }));

describe('LiveUpdates transport flag', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });
  it('calls nothing by default: the fixture shows', () => {
    const fetch = streamReply();
    vi.stubGlobal('fetch', fetch);
    mount(undefined);
    expect(fetch).not.toHaveBeenCalled();
  });
  it('with the flag on, opens the same-origin stream with the cookie, the page language and only surfaces', () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_UPDATES', '1');
    const fetch = streamReply();
    vi.stubGlobal('fetch', fetch);
    mount(undefined, undefined, 'ar');
    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/v1/agent/updates');
    expect(init.credentials).toBe('same-origin');
    expect((init.headers as Record<string, string>)['accept-language']).toBe('ar');
    expect(JSON.parse(init.body as string)).toEqual({ surfaces: ['board', 'inbox', 'hr', 'agents'] });
  });
  it('with the flag on and no session, opens nothing', () => {
    vi.stubEnv('NEXT_PUBLIC_LIVE_UPDATES', '1');
    const fetch = streamReply();
    vi.stubGlobal('fetch', fetch);
    mount(undefined, { status: 'signedOut' });
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('LiveUpdates', () => {
  it('opens one stream for all surfaces, shows items, and closes it on unmount', () => {
    const feed = createFakeFeed();
    mount(feed);
    expect(feed.requests).toEqual<UpdatesRequest[]>([{ surfaces: ['board', 'inbox', 'hr', 'agents'] }]);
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
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr', 'agents'], cursor: 'c1.a' });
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
    expect(feed.requests.at(-1)).toEqual({ surfaces: ['board', 'inbox', 'hr', 'agents'] });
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

describe('LiveUpdates reset on a change of who is looking', () => {
  const claims = (fixtureSession as Extract<SessionState, { status: 'ready' }>).claims;
  it.each<[string, Partial<SessionClaims>]>([
    ['person', { personId: 'person-fixture-other' }],
    ['role set', { roles: ['accountant'] }],
    ['session version', { sessionVersion: 2 }],
  ])('a new %s drops what was shown and opens a stream with no cursor', async (_what, change) => {
    const feed = createFakeFeed();
    mount(feed, undefined, 'en', async () => ({ ok: true, claims: { ...claims, ...change } }));
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a', { params: { name: 'First reader item' } }));
    });
    await act(async () => {
      await switchTo!('any-other-id');
    });
    expect(host!.textContent).not.toContain('First reader item');
    expect(feed.requests).toHaveLength(2);
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr', 'agents'] });
  });
});

describe('LiveUpdates reopen after a failure', () => {
  const t = messages.en.notifications;
  const fail = (feed: ReturnType<typeof createFakeFeed>) => act(() => feed.end('failed'));
  const wait = () => act(() => vi.advanceTimersByTime(MAX_RESUME_MS));

  it('reopens a failed stream from its cursor, without a warning', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    act(() => {
      feed.emit(started());
      feed.emit(note('n1', 'c1.a'));
    });
    fail(feed);
    expect(host!.textContent).not.toContain(t.error);
    act(() => vi.advanceTimersByTime(RESUME_MS));
    expect(feed.requests[1]).toEqual({ surfaces: ['board', 'inbox', 'hr', 'agents'], cursor: 'c1.a' });
  });

  it('backs off, and warns only after several failures in a row, keeping the warning while it retries', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    for (let i = 1; i < WARN_AFTER; i++) {
      fail(feed);
      expect(host!.textContent).not.toContain(t.error);
      wait();
    }
    fail(feed);
    expect(host!.textContent).toContain(t.error);
    act(() => vi.advanceTimersByTime(RESUME_MS));
    expect(feed.requests).toHaveLength(WARN_AFTER); // nothing arrived: longer than the first delay
    wait();
    expect(feed.requests).toHaveLength(WARN_AFTER + 1);
    expect(host!.textContent).toContain(t.error); // still warning while that attempt connects
    act(() => {
      feed.emit(started());
      vi.advanceTimersByTime(HEALTHY_MS);
      feed.emit(ping('c1.p'));
    });
    expect(host!.textContent).not.toContain(t.error);
    fail(feed);
    expect(host!.textContent).not.toContain(t.error); // the count started again
  });

  it('streams that fail soon after a heartbeat still back off and warn', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    for (let i = 1; i <= WARN_AFTER; i++) {
      act(() => {
        feed.emit(started());
        feed.emit(ping(`c1.p${i}`)); // a new cursor on every stream
      });
      fail(feed);
      const delay = RESUME_MS * 2 ** (i - 1);
      act(() => vi.advanceTimersByTime(delay - 1));
      expect(feed.requests).toHaveLength(i);
      act(() => vi.advanceTimersByTime(1));
      expect(feed.requests).toHaveLength(i + 1);
    }
    expect(host!.textContent).toContain(t.error);
  });

  it('a stream that stayed up reopens after the first delay again', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    fail(feed);
    wait();
    fail(feed);
    wait();
    act(() => {
      feed.emit(started());
      vi.advanceTimersByTime(HEALTHY_MS);
      feed.emit(ping('c1.p'));
    });
    fail(feed);
    act(() => vi.advanceTimersByTime(RESUME_MS));
    expect(feed.requests).toHaveLength(4);
  });

  it('cancels a pending reopen when unmounted', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    fail(feed);
    act(() => root!.unmount());
    root = null;
    wait();
    expect(feed.requests).toHaveLength(1);
  });

  it('keeps retrying a port whose open ends the stream at once', () => {
    vi.useFakeTimers();
    let opens = 0;
    const port: UpdatesPort = {
      open(_request, on) {
        opens += 1;
        on.end('failed');
        return () => {};
      },
    };
    mount(port as ReturnType<typeof createFakeFeed>);
    for (let i = 0; i < 4; i++) wait();
    expect(opens).toBe(5);
    expect(host!.textContent).toContain(t.error);
  });

  it('an error frame also reopens', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    act(() => {
      feed.emit(started());
      feed.emit({ type: 'RUN_ERROR', message: 'x', code: 'unavailable' });
    });
    wait();
    expect(feed.requests).toHaveLength(2);
  });

  it('does not say updates are paused while a normal end is about to reopen', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    act(() => {
      feed.emit(started());
      feed.emit(ping('c1.p'));
      feed.end('finished');
    });
    expect(host!.textContent).not.toContain(t.paused);
  });

  it('never reopens after access ends', () => {
    vi.useFakeTimers();
    const feed = createFakeFeed();
    mount(feed);
    act(() => feed.end('denied'));
    wait();
    wait();
    expect(feed.requests).toHaveLength(1);
    expect(host!.textContent).toContain(t.denied);
  });
});
