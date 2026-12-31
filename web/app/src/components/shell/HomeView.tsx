'use client';

import { useEffect, useMemo, useState } from 'react';
import { homeParts } from '../../access/pages';
import { fixtureHomePort, type HomePort } from '../../home/port';
import { nothingIn, shownTo } from '../../home/parts';
import type { HomeOverview } from '../../home/types';
import type { SessionClaims } from '../../lib/session';
import { HomeScreen } from '../home/HomeScreen';
import { RoleStart } from './RoleStart';
import { useSession } from './SessionProvider';

/** The start page: the parts of the company overview that the table opens (access/pages.ts), and for everybody else the pages their roles open. */
export function HomeView({ port = fixtureHomePort }: { port?: HomePort }) {
  const { session, access } = useSession();
  // Kept with the claims they were read for: under another company, person or role set they are not there.
  const [read, setRead] = useState<{ of: SessionClaims; data: HomeOverview | null }>();
  // A person without the overview never gets it read for them.
  const roles = session.status === 'ready' ? session.claims.roles : undefined;
  const parts = useMemo(() => homeParts(access.plan, roles ?? []), [access.plan, roles]);
  const claims = session.status === 'ready' && parts.length > 0 ? session.claims : null;

  useEffect(() => {
    if (!claims) return;
    const left = new AbortController();
    setRead(undefined);
    const keep = (data: HomeOverview | null) => !left.signal.aborted && setRead({ of: claims, data });
    port.overview(claims, left.signal, parts).then(keep, () => keep(null));
    return () => left.abort();
  }, [claims, parts, port]);

  if (session.status !== 'ready') return null;
  const company = session.memberships.find((m) => m.tenantId === session.claims.tenantId)?.name ?? '';
  const mine = read?.of === claims ? read : undefined;
  const shown = mine?.data ? shownTo(parts, mine.data) : null;
  // Nothing to draw in the open parts: the list of pages helps more than an empty page.
  if (!claims || (shown && nothingIn(shown))) return <RoleStart company={company} />;
  // While loading (and when the port has no overview) the header and Ask Seshna still show; records live in the navigation.
  return <HomeScreen data={shown} loading={!mine} company={company} person={session.displayName} />;
}
