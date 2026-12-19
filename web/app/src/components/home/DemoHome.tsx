'use client';

// WEB-062: in the demo, home's month sales is the reports figure, including orders created in this tab.
import { useMemo } from 'react';
import { useTranslations } from 'next-intl';
import { fixtureHomePort } from '../../home/port';
import { demoHomePort, demoStoreEnabled } from '../../records/demoStore';
import { Alert } from '../../ui';
import { HomeView } from '../shell/HomeView';
import { useSession } from '../shell/SessionProvider';

export function DemoHome() {
  const t = useTranslations('records.demo');
  const { session } = useSession();
  const tenantId = session.status === 'ready' ? session.claims.tenantId : '';
  const demo = demoStoreEnabled() && tenantId !== '';
  const port = useMemo(() => (demo ? demoHomePort(fixtureHomePort, tenantId) : fixtureHomePort), [demo, tenantId]);
  return (
    <>
      {demo ? <Alert tone="info">{`${t('note')} ${t('salesNote')}`}</Alert> : null}
      <HomeView port={port} />
    </>
  );
}
