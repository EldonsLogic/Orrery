'use client';

import { useEffect, useState } from 'react';
import { opensOverview } from '../../access/pages';
import { fixtureHomePort, type HomePort } from '../../home/port';
import type { HomeOverview } from '../../home/types';
import { HomeScreen } from '../home/HomeScreen';
import { RoleStart } from './RoleStart';
import { useSession } from './SessionProvider';

/** The start page: the company overview for a role whose plan asks for it, and for everybody else the pages their roles open. */
export function HomeView({ port = fixtureHomePort }: { port?: HomePort }) {
  const { session, access } = useSession();
  const [data, setData] = useState<HomeOverview | null | undefined>(undefined);
  // A person without the overview never gets it read for them.
  const claims = session.status === 'ready' && opensOverview(access.plan, session.claims.roles) ? session.claims : null;

  useEffect(() => {
    if (!claims) return;
    const left = new AbortController();
    setData(undefined);
    port.overview(claims, left.signal).then((o) => !left.signal.aborted && setData(o), () => !left.signal.aborted && setData(null));
    return () => left.abort();
  }, [claims, port]);

  if (session.status !== 'ready') return null;
  const company = session.memberships.find((m) => m.tenantId === session.claims.tenantId)?.name ?? '';
  if (!claims) return <RoleStart company={company} />;
  // While loading (and when the port has no overview) the header and Ask Seshna still show; records live in the navigation.
  return <HomeScreen data={data ?? null} loading={data === undefined} company={company} person={session.displayName} />;
}
