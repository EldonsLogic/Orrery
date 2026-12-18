// @vitest-environment jsdom
// OPR-027: one stream per tab, the unread badge in the shell and the reload of a surface when its revision changes.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, useEffect } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { messages } from '../i18n';
import { Providers } from '../components/Providers';
import { AppShell } from '../components/shell/AppShell';
import { SessionProvider, useSession } from '../components/shell/SessionProvider';
import { fixtureSession, type SessionState } from '../lib/session';
import { createFakeFeed, live, note, started } from './fake';
import { LiveUpdates, surfaceOf } from './LiveUpdates';
import type { Surface } from './wire';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const route = vi.hoisted(() => ({ path: '/inbox/' }));
vi.mock('next/navigation', () => ({ usePathname: () => route.path }));

let root: Root | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  route.path = '/inbox/';
});

let mounts = 0;
let switchWorkspace: (tenantId: string) => Promise<void>;
function Page() {
  switchWorkspace = useSession().switchWorkspace;
  useEffect(() => void (mounts += 1), []);
  return (
    <>
      <input aria-label="draft" />
      <button type="button">page</button>
    </>
  );
}

const mount = (path: string, list = false, fixture = false, session?: SessionState) => {
  route.path = path;
  mounts = 0;
  window.matchMedia ??= ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
  const feed = createFakeFeed();
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  let port: typeof feed | undefined = fixture ? undefined : feed;
  const render = () =>
    act(() =>
      root!.render(
        <Providers>
          <SessionProvider initial={session}>
            <AppShell updatesPort={port}>
              <Page />
              {list ? <LiveUpdates /> : null}
            </AppShell>
          </SessionProvider>
        </Providers>,
      ),
    );
  render();
  act(() => feed.emit(started()));
  const go = (next: string) => {
    route.path = next;
    render();
  };
  const replace = () => {
    port = createFakeFeed();
    render();
    act(() => port!.emit(started()));
    return port;
  };
  return { feed, go, replace };
};
const badge = () => host!.querySelector<HTMLAnchorElement>('header [data-testid="shell-unread"]');
const update = (feed: ReturnType<typeof createFakeFeed>, cursor: string, surface: Surface) => act(() => feed.emit(live(cursor, surface)));

describe('shell unread badge', () => {
  it('shows on a screen without the list, only while something is unread', () => {
    const { feed } = mount('/payroll/');
    expect(badge()).toBeNull();
    act(() => {
      feed.emit(note('n1', 'c1.a'));
      feed.emit(note('n2', 'c1.b'));
    });
    expect(badge()!.getAttribute('aria-label')).toBe(`${messages.ar.notifications.title}: إشعاران غير مقروءين (2)`);
    expect(badge()!.getAttribute('href')).toMatch(/^\/home\/?$/);
  });
  it('shares one stream with the list, and mark all as read clears it', () => {
    const { feed } = mount('/home/', true);
    act(() => feed.emit(note('n1', 'c1.a')));
    expect(feed.requests).toHaveLength(1);
    expect(badge()).not.toBeNull();
    const markRead = [...host!.querySelectorAll('button')].find((b) => b.textContent === messages.ar.notifications.markRead)!;
    act(() => markRead.click());
    expect(badge()).toBeNull();
  });
  it('is cleared when the workspace changes', async () => {
    const { feed } = mount('/home/');
    act(() => feed.emit(note('n1', 'c1.a')));
    expect(badge()).not.toBeNull();
    await act(() => switchWorkspace('tenant-fixture-b'));
    expect(feed.requests).toHaveLength(2);
    expect(badge()).toBeNull();
  });
  it('is cleared when access ends', () => {
    const { feed } = mount('/home/');
    act(() => feed.emit(note('n1', 'c1.a')));
    expect(badge()).not.toBeNull();
    act(() => feed.end('denied'));
    expect(badge()).toBeNull();
  });
  it('opens no stream without a workspace', () => {
    const { feed } = mount('/home/', false, false, { ...fixtureSession, memberships: [] } as SessionState);
    expect(feed.requests).toHaveLength(0);
    expect(badge()).toBeNull();
  });
  it('keeps the stream and the count across navigation', () => {
    const { feed, go } = mount('/home/');
    act(() => feed.emit(note('n1', 'c1.a')));
    go('/inbox/');
    expect(feed.requests).toHaveLength(1);
    expect(feed.closed).toBe(0);
    expect(badge()).not.toBeNull();
  });
});

describe('surface reload', () => {
  it('maps only the screens that show a surface', () => {
    expect(['/inbox/', '/inbox/t1/', '/projects/', '/payroll/', '/home/'].map(surfaceOf)).toEqual(['inbox', 'inbox', 'board', null, null]);
  });
  it.each([
    ['/inbox/', 'inbox'],
    ['/projects/', 'board'],
  ] as const)('mounts %s again when its revision changes', (path, surface) => {
    const { feed } = mount(path);
    expect(mounts).toBe(1);
    update(feed, 'c1.a', surface);
    expect(mounts).toBe(2);
    update(feed, 'c1.b', surface);
    expect(mounts).toBe(3);
  });
  it('does not mount again when a new client starts from nothing', () => {
    const { feed, replace } = mount('/projects/');
    update(feed, 'c1.a', 'board');
    expect(mounts).toBe(2);
    const next = replace();
    expect(mounts).toBe(2);
    update(next, 'c1.b', 'board');
    expect(mounts).toBe(3);
  });
  it('leaves the fixture default alone: no screen is mounted again', async () => {
    mount('/projects/', false, true);
    await act(async () => {});
    expect(badge()).not.toBeNull();
    expect(mounts).toBe(1);
  });
  it('leaves the screen alone for another surface or an unmapped route', () => {
    const { feed, go } = mount('/inbox/');
    update(feed, 'c1.a', 'board');
    expect(mounts).toBe(1);
    go('/payroll/');
    update(feed, 'c1.b', 'hr');
    expect(mounts).toBe(1);
  });
  it('does not mount again just because the route changes to a surface that already moved', () => {
    const { feed, go } = mount('/home/');
    update(feed, 'c1.a', 'inbox');
    go('/inbox/');
    expect(mounts).toBe(1);
  });
  it('keeps what the user typed, until they leave the page', () => {
    const { feed, go } = mount('/inbox/');
    const input = host!.querySelector('input')!;
    act(() => void input.dispatchEvent(new Event('input', { bubbles: true })));
    update(feed, 'c1.a', 'inbox');
    expect(mounts).toBe(1);
    go('/projects/');
    update(feed, 'c1.b', 'board');
    expect(mounts).toBe(2);
  });
  it('does not take focus away from the user', () => {
    const { feed } = mount('/inbox/');
    const button = [...host!.querySelectorAll('button')].find((b) => b.textContent === 'page')!;
    button.focus();
    update(feed, 'c1.a', 'inbox');
    expect(mounts).toBe(1);
    expect(document.activeElement).toBe(button);
  });
  const pageButton = () => [...host!.querySelectorAll('button')].find((b) => b.textContent === 'page')!;
  it('keeps what the user set by clicking, though focus has left (Safari does not focus a clicked button)', () => {
    const { feed } = mount('/inbox/');
    act(() => pageButton().click());
    update(feed, 'c1.a', 'inbox');
    expect(mounts).toBe(1);
  });
  it('does not remount between a press and its click (focus leaves on the press)', () => {
    const { feed } = mount('/inbox/');
    act(() => pageButton().focus()); // keyboard focus, untouched
    update(feed, 'c1.a', 'inbox'); // held for focus
    act(() => {
      pageButton().dispatchEvent(new Event('pointerdown', { bubbles: true }));
      pageButton().blur(); // Safari: the press blurs, relatedTarget null
    });
    expect(mounts).toBe(1);
  });
  it('applies a skipped update once focus leaves an untouched page', () => {
    const { feed } = mount('/inbox/');
    act(() => pageButton().focus());
    update(feed, 'c1.a', 'inbox');
    act(() => host!.querySelector('input')!.focus());
    expect(mounts).toBe(1); // focus is still in the page
    act(() => host!.querySelector('input')!.blur());
    expect(mounts).toBe(2);
  });
  it('does not apply it on blur to a page the user has touched', () => {
    const { feed } = mount('/inbox/');
    act(() => {
      pageButton().focus();
      pageButton().click();
    });
    update(feed, 'c1.a', 'inbox');
    act(() => pageButton().blur());
    expect(mounts).toBe(1);
  });
  it('drops a skipped update when the user navigates', () => {
    const { feed, go } = mount('/inbox/');
    act(() => pageButton().focus());
    update(feed, 'c1.a', 'inbox');
    go('/projects/');
    act(() => {
      pageButton().focus();
      pageButton().blur();
    });
    expect(mounts).toBe(1);
  });
});
