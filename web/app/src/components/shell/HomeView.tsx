'use client';

import { useEffect, useState } from 'react';
import { opensOverview } from '../../access/pages';
import { fixtureHomePort, type HomePort } from '../../home/port';
import type { HomeOverview } from '../../home/types';
import type { SessionClaims } from '../../lib/session';
import { HomeScreen } from '../home/HomeScreen';
import { RoleStart } from './RoleStart';
import { useSession } from './SessionProvider';

/** The start page: the company overview for a role whose plan asks for it, and for everybody else the pages their roles open. */
export function HomeView({ port = fixtureHomePort }: { port?: HomePort }) {
  const { session, access } = useSession();
  // Kept with the claims they were read for: under another company, person or role set they are not there.
  const [read, setRead] = useState<{ of: SessionClaims; data: HomeOverview | null }>();
  // A person without the overview never gets it read for them.
  const claims = session.status === 'ready' && opensOverview(access.plan, session.claims.roles) ? session.claims : null;

  useEffect(() => {
    if (!claims) return;
    const left = new AbortController();
    setRead(undefined);
    const keep = (data: HomeOverview | null) => !left.signal.aborted && setRead({ of: claims, data });
    port.overview(claims, left.signal).then(keep, () => keep(null));
    return () => left.abort();
  }, [claims, port]);

  if (session.status !== 'ready') return null;
  const company = session.memberships.find((m) => m.tenantId === session.claims.tenantId)?.name ?? '';
  if (!claims) return <RoleStart company={company} />;
  const mine = read?.of === claims ? read : undefined;
  // While loading (and when the port has no overview) the header and Ask Seshna still show; records live in the navigation.
  return <HomeScreen data={mine?.data ?? null} loading={!mine} company={company} person={session.displayName} />;
}
