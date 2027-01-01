'use client';

// WEB-062: in the demo, home also shows the orders created in this tab, for whoever sees the orders and the money of the day (access/pages.ts).
import { useTranslations } from 'next-intl';
import { homeParts } from '../../access/pages';
import { demoStoreEnabled } from '../../records/demoStore';
import { fixturePeriods } from '../../reports/fixture';
import { Alert } from '../../ui';
import { DraftOrdersLine } from '../records/DraftOrdersLine';
import { HomeView } from '../shell/HomeView';
import { useSession } from '../shell/SessionProvider';

export function DemoHome() {
  const t = useTranslations('records.demo');
  const { session, access } = useSession();
  const claims = demoStoreEnabled() && session.status === 'ready' ? session.claims : null;
  return (
    <>
      {claims ? <Alert tone="info">{t('note')}</Alert> : null}
      {claims && homeParts(access.plan, claims.roles).includes('today') ? <DraftOrdersLine scope={claims.tenantId} period={fixturePeriods[0]!.period} /> : null}
      <HomeView />
    </>
  );
}
