'use client';

import { createContext, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore, type FocusEvent, type ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { sampleNotices } from '../access/pages';
import { useSession } from '../components/shell/SessionProvider';
import type { Locale } from '../i18n';
import { formatNumber } from '../lib/format';
import { Badge } from '../ui';
import { createUpdatesClient, type UpdatesPort, type UpdatesState } from './client';
import { createFixturePort } from './fake';
import { createSsePort } from './ssePort';
import { unreadCount, UpdatesView } from './UpdatesView';
import { SURFACES, type Notification, type Surface } from './wire';
import styles from './UpdatesView.module.css';

/** A stream the server ended normally (its deadline) is reopened after this long, resuming from the cursor. */
export const RESUME_MS = 3000;
/** Failed streams, and streams that end with nothing received, back off, doubling up to this. */
export const MAX_RESUME_MS = 60_000;
/** A failed stream is reopened quietly; the list warns after this many failures in a row. */
export const WARN_AFTER = 3;

/**
 * Off unless the build sets NEXT_PUBLIC_LIVE_UPDATES=1; the default is the synthetic fixture port. With it on, the list
 * reads the same-origin stream (`POST /v1/agent/updates`) with the gateway's session cookie. `Dependencies.updates`
 * stays unset in every deployed environment until the async stream lands, so a deployed build leaves it off.
 */
export const liveUpdatesEnabled = () => process.env.NEXT_PUBLIC_LIVE_UPDATES === '1';

type Feed = {
  /** False until there is a session to read for. */
  ready: boolean;
  state: UpdatesState;
  retry: () => void;
  read: ReadonlySet<Notification>;
  markAllRead: () => void;
};
const UpdatesContext = createContext<Feed | null>(null);

/**
 * The one stream of a tab (OPR-027), shared by the shell badge, the list and the surface reload. The server decides
 * which surfaces the caller may see; asking for all of them is safe. A new client per tenant, roles and session version:
 * a workspace switch or a role change drops everything shown and its cursor. Fixture port by default;
 * `liveUpdatesEnabled` switches to the stream port. `enabled={false}` opens nothing.
 */
export function UpdatesProvider({ port, enabled = true, children }: { port?: UpdatesPort; enabled?: boolean; children: ReactNode }) {
  const { session, access } = useSession();
  const locale = useLocale();
  const claims = enabled && session.status === 'ready' ? session.claims : null;
  const identity = claims ? JSON.stringify([claims.tenantId, claims.personId, [...claims.roles].sort(), claims.sessionVersion]) : null;
  const client = useMemo(
    () => {
      const real = port ?? (liveUpdatesEnabled() ? createSsePort({ locale: () => locale }) : null);
      return real ? createUpdatesClient(real, [...SURFACES]) : createUpdatesClient(createFixturePort(), sampleNotices(access.plan, claims?.roles ?? []));
    },
    // identity is the reset key: a new tenant, person, role set or session gets a new client with nothing in it.
    // A language change also starts a new client: items shown and the stream restart, intended so text matches the page language.
    [port, identity, locale, access.plan],
  );
  const state = useSyncExternalStore(client.subscribe, client.getState, client.getState);
  // Kept by object, not id: a repeated id is a new object and counts as unread again.
  const [read, setRead] = useState<ReadonlySet<Notification>>(new Set());
  const backoff = useRef({ cursor: null as string | null, quick: 0 });

  useEffect(() => {
    // Read marks belong to one identity: keep no objects of the previous one.
    setRead((r) => (r.size ? new Set() : r));
    if (!identity) return;
    backoff.current = { cursor: null, quick: 0 };
    client.connect();
    return client.close;
  }, [client, identity]);

  useEffect(() => {
    if (state.status !== 'closed' && state.status !== 'error') return;
    const b = backoff.current;
    // A failure waits longer each time, whatever it sent; a normal end waits longer only if it sent nothing.
    if (state.status === 'error') b.quick = state.failures - 1;
    else b.quick = state.cursor === b.cursor ? b.quick + 1 : 0;
    b.cursor = state.cursor;
    const delay = Math.min(RESUME_MS * 2 ** b.quick, MAX_RESUME_MS);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const reopen = () => {
      if (document.hidden) return; // a hidden tab opens no new stream; reopened when shown
      document.removeEventListener('visibilitychange', reopen);
      client.connect();
    };
    timer = setTimeout(() => {
      timer = undefined;
      if (document.hidden) document.addEventListener('visibilitychange', reopen);
      else client.connect();
    }, delay);
    return () => {
      if (timer) clearTimeout(timer);
      document.removeEventListener('visibilitychange', reopen);
    };
    // failures: a port that ends inside open() leaves the status at error, and the next reopen still has to be set.
  }, [client, state.status, state.cursor, state.failures]);

  const feed = useMemo<Feed>(
    () => ({ ready: identity !== null, state, retry: client.connect, read, markAllRead: () => setRead(new Set(client.getState().items)) }),
    [identity, state, client, read],
  );
  return <UpdatesContext.Provider value={feed}>{children}</UpdatesContext.Provider>;
}

/** What the list says while a stream is reopening by itself: nothing, until failures repeat. */
function shown(state: UpdatesState): UpdatesState {
  if (state.status === 'denied' || state.status === 'live') return state;
  if (state.failures >= WARN_AFTER) return { ...state, status: 'error' };
  if (state.status === 'closed') return { ...state, status: 'live' };
  return state.status === 'error' ? { ...state, status: 'connecting' } : state;
}

function List() {
  const feed = useContext(UpdatesContext)!;
  if (!feed.ready) return null;
  return <UpdatesView state={shown(feed.state)} onRetry={feed.retry} read={feed.read} onMarkRead={feed.markAllRead} />;
}

/** The notification list. Inside the shell it reads the shared stream (`port` is then unused); alone it opens its own. */
export function LiveUpdates({ port }: { port?: UpdatesPort }) {
  if (useContext(UpdatesContext)) return <List />;
  return (
    <UpdatesProvider port={port}>
      <List />
    </UpdatesProvider>
  );
}

/** The top bar's unread count, linking to the list on home. Nothing while all is read. */
export function UnreadLink() {
  const t = useTranslations('notifications');
  const locale = useLocale() as Locale;
  const feed = useContext(UpdatesContext);
  const count = feed ? unreadCount(feed.state.items, feed.read) : 0;
  if (count === 0) return null;
  const n = formatNumber(locale, count, 'latn');
  const text = t('unread', { count, n });
  return (
    <Link href="/home/" className={styles.shellLink} aria-label={t('unreadLink', { title: t('title'), text, n })} data-testid="shell-unread">
      <Badge tone="warning">
        <span className={styles.shellText}>{text}</span>
        <span className={styles.shellNumber}>{n}</span>
      </Badge>
    </Link>
  );
}

/**
 * The surface a shell route shows. Only routes whose screen is that surface: there is no HR screen yet.
 * A new surface screen is added here.
 */
export const surfaceOf = (pathname: string): Surface | null =>
  pathname.startsWith('/inbox') ? 'inbox' : pathname.startsWith('/projects') ? 'board' : null;

/**
 * The shell's page content. When the revision of the surface on screen changes, the screen is mounted again so it
 * reads its data afresh. Never while the user has typed, pressed or clicked on this page or has focus in it: that would lose
 * their work. An update skipped for focus alone is applied when focus leaves; on a page the user has typed or
 * clicked on, the next navigation reads afresh.
 */
export function SurfaceContent({ pathname, className, children }: { pathname: string; className?: string; children: ReactNode }) {
  const feed = useContext(UpdatesContext);
  const surface = surfaceOf(pathname);
  const revision = surface && feed ? feed.state.revisions[surface] : 0;
  const box = useRef<HTMLDivElement>(null);
  const touched = useRef(false);
  const pending = useRef(false);
  const seen = useRef({ pathname, revision });
  const [generation, setGeneration] = useState(0);
  const onTouched = () => void (touched.current = true);
  // Focus moving within the page, or the window losing focus, is not leaving it.
  const onBlur = (e: FocusEvent) => {
    if (!pending.current || touched.current || box.current?.contains(e.relatedTarget) || document.activeElement === e.target) return;
    pending.current = false;
    setGeneration((g) => g + 1);
  };

  useEffect(() => {
    const last = seen.current;
    seen.current = { pathname, revision };
    if (last.pathname !== pathname) {
      touched.current = false; // a new page loads its own data
      pending.current = false;
      return;
    }
    // A lower number is a new client starting again, not news: the screen already has what it read.
    if (revision <= last.revision) return;
    if (touched.current || box.current?.contains(document.activeElement)) {
      pending.current = true;
      return;
    }
    pending.current = false;
    setGeneration((g) => g + 1);
  }, [pathname, revision]);

  return (
    <div key={generation} ref={box} className={className} onInputCapture={onTouched} onChangeCapture={onTouched} onPointerDownCapture={onTouched} onClickCapture={onTouched} onBlur={onBlur}>
      {children}
    </div>
  );
}
