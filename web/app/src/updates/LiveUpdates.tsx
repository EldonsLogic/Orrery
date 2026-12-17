'use client';

import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { useLocale } from 'next-intl';
import { useSession } from '../components/shell/SessionProvider';
import { createUpdatesClient, type UpdatesPort } from './client';
import { createFixturePort } from './fake';
import { createSsePort } from './ssePort';
import { UpdatesView } from './UpdatesView';
import { SURFACES } from './wire';

/** A stream the server ended normally (its deadline) is reopened after this long, resuming from the cursor. */
export const RESUME_MS = 3000;
/** Streams that end with nothing received back off, doubling up to this. */
export const MAX_RESUME_MS = 60_000;

/**
 * Off unless the build sets NEXT_PUBLIC_LIVE_UPDATES=1; the default is the synthetic fixture port. With it on, the list
 * reads the same-origin stream (`POST /v1/agent/updates`) with the gateway's session cookie. `Dependencies.updates`
 * stays unset in every deployed environment until the async stream lands, so a deployed build leaves it off.
 */
export const liveUpdatesEnabled = () => process.env.NEXT_PUBLIC_LIVE_UPDATES === '1';

/**
 * Mounts the notification list (OPR-027). The server decides which surfaces the caller may see; asking for all
 * three is safe. A new client per tenant, roles and session version: a workspace switch or a role change drops
 * everything shown and its cursor. Fixture port by default; `liveUpdatesEnabled` switches to the stream port.
 */
export function LiveUpdates({ port }: { port?: UpdatesPort }) {
  const { session } = useSession();
  const locale = useLocale();
  const claims = session.status === 'ready' ? session.claims : null;
  const identity = claims ? JSON.stringify([claims.tenantId, [...claims.roles].sort(), claims.sessionVersion]) : null;
  const client = useMemo(
    () => createUpdatesClient(port ?? (liveUpdatesEnabled() ? createSsePort({ locale: () => locale }) : createFixturePort()), [...SURFACES]),
    // identity is the reset key: a new tenant, role set or session gets a new client with nothing in it.
    // A language change also starts a new client: items shown and the stream restart, intended so text matches the page language.
    [port, identity, locale],
  );
  const state = useSyncExternalStore(client.subscribe, client.getState, client.getState);
  const backoff = useRef({ cursor: null as string | null, quick: 0 });

  useEffect(() => {
    if (!identity) return;
    backoff.current = { cursor: null, quick: 0 };
    client.connect();
    return client.close;
  }, [client, identity]);

  useEffect(() => {
    if (state.status !== 'closed') return;
    const b = backoff.current;
    b.quick = state.cursor === b.cursor ? b.quick + 1 : 0; // nothing arrived on that stream: wait longer
    b.cursor = state.cursor;
    const delay = Math.min(RESUME_MS * 2 ** b.quick, MAX_RESUME_MS);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const reopen = () => {
      if (document.hidden) return; // a hidden tab holds no server slot; reopened when shown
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
  }, [client, state.status, state.cursor]);

  if (!claims) return null;
  return <UpdatesView state={state} onRetry={client.connect} />;
}
