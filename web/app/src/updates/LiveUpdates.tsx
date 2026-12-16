'use client';

import { useEffect, useMemo, useSyncExternalStore } from 'react';
import { useSession } from '../components/shell/SessionProvider';
import { createUpdatesClient, type UpdatesPort } from './client';
import { createFixturePort } from './fake';
import { UpdatesView } from './UpdatesView';
import { SURFACES } from './wire';

/** A stream the server ended normally (its deadline) is reopened after this long, resuming from the cursor. */
export const RESUME_MS = 3000;

/**
 * Mounts the notification list (OPR-027). The server decides which surfaces the caller may see; asking for all
 * three is safe. A new client per session claims: a workspace switch or a role change drops everything shown.
 * Fixture port by default: `createSsePort` is built but waits for the gateway cookie session (Q-270 item 5).
 */
export function LiveUpdates({ port }: { port?: UpdatesPort }) {
  const { session } = useSession();
  const claims = session.status === 'ready' ? session.claims : null;
  const client = useMemo(() => createUpdatesClient(port ?? createFixturePort(), [...SURFACES]), [port, claims]);
  const state = useSyncExternalStore(client.subscribe, client.getState, client.getState);

  useEffect(() => {
    if (!claims) return;
    client.connect();
    return client.close;
  }, [client, claims]);

  useEffect(() => {
    if (state.status !== 'closed') return;
    const timer = setTimeout(client.connect, RESUME_MS);
    return () => clearTimeout(timer);
  }, [client, state.status]);

  if (!claims) return null;
  return <UpdatesView state={state} onRetry={client.connect} />;
}
