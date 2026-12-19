'use client';

// WEB-062: in the demo, home also shows the orders created in this tab, for the roles that see sales figures.
import { useTranslations } from 'next-intl';
import { FINANCE_ROLES } from '../../home/port';
import { demoStoreEnabled } from '../../records/demoStore';
import { fixturePeriods } from '../../reports/fixture';
import { Alert } from '../../ui';
import { DraftOrdersLine } from '../records/DraftOrdersLine';
import { HomeView } from '../shell/HomeView';
import { useSession } from '../shell/SessionProvider';

export function DemoHome() {
  const t = useTranslations('records.demo');
  const { session } = useSession();
  const claims = demoStoreEnabled() && session.status === 'ready' ? session.claims : null;
  return (
    <>
      {claims ? <Alert tone="info">{t('note')}</Alert> : null}
      {claims?.roles.some((r) => FINANCE_ROLES.includes(r)) ? <DraftOrdersLine scope={claims.tenantId} period={fixturePeriods[0]!.period} /> : null}
      <HomeView />
    </>
  );
}
