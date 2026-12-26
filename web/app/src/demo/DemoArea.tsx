'use client';

import type { ReactNode } from 'react';
import { AppShell } from '../components/shell/AppShell';
import { GroupNotice } from '../components/shell/GroupNotice';
import { SessionProvider } from '../components/shell/SessionProvider';
import type { SessionState } from '../lib/session';

// What the screens read to draw themselves for an owner. It grants nothing: the service decides from the cookie alone.
const OWNER: SessionState = {
  status: 'ready',
  displayName: '',
  claims: { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 },
  memberships: [{ tenantId: 'demo', name: '', status: 'active' }],
};

/**
 * The product's own screens inside the online judge demo: its menu, and above each page the line that says whose data it shows.
 * NO SESSION CHECK YET: it comes with PR 1067. A demo build without it draws every page for anyone, so it must not go online.
 */
export function DemoArea({ brand, children }: { brand: ReactNode; children: ReactNode }) {
  return (
    <SessionProvider initial={OWNER}>
      <AppShell brand={brand} demoNotice={<GroupNotice />}>
        {children}
      </AppShell>
    </SessionProvider>
  );
}
