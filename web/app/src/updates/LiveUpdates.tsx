'use client';

import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { useSession } from '../components/shell/SessionProvider';
import { createUpdatesClient, type UpdatesPort } from './client';
import { createFixturePort } from './fake';
import { UpdatesView } from './UpdatesView';
import { SURFACES } from './wire';

/** A stream the server ended normally (its deadline) is reopened after this long, resuming from the cursor. */
export const RESUME_MS = 3000;
/** Streams that end with nothing received back off, doubling up to this. */
export const MAX_RESUME_MS = 60_000;

/**
 * Mounts the notification list (OPR-027). The server decides which surfaces the caller may see; asking for all
 * three is safe. A new client per tenant, roles and session version: a workspace switch or a role change drops
 * everything shown and its cursor. Fixture port by default: `createSsePort` is built but is wired only once the
 * gateway cookie session exists (Q-270 item 5); until then this shows synthetic data.
 */
export function LiveUpdates({ port }: { port?: UpdatesPort }) {
  const { session } = useSession();
  const claims = session.status === 'ready' ? session.claims : null;
  const identity = claims ? JSON.stringify([claims.tenantId, [...claims.roles].sort(), claims.sessionVersion]) : null;
  const client = useMemo(
    () => createUpdatesClient(port ?? createFixturePort(), [...SURFACES]),
    // identity is the reset key: a new tenant, role set or session gets a new client with nothing in it
    [port, identity],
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
