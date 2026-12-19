'use client';

import { useEffect, useMemo, useState } from 'react';
import { useTranslations } from 'next-intl';
import { demoStoreEnabled } from '../../../records/demoStore';
import { fakePort } from '../../../reports/fixture';
import { createDemoReportsPort } from '../../../reports/demoPort';
import { DraftOrdersLine } from '../../../components/records/DraftOrdersLine';
import { createHttpReportsPort } from '../../../reports/httpPort';
import { liveServices } from '../../../lib/live';
import { identityOf, liveDataEnabled, recentPeriods, useListDenied } from '../../../lib/liveData';
import type { SessionClaims } from '../../../lib/session';
import { useSession } from '../../../components/shell/SessionProvider';
import { ReportsMessages, ReportsView } from '../../../components/reports/ReportsView';
import styles from '../../../components/reports/Reports.module.css';
import type { PeriodOption } from '../../../reports/types';
import { Alert } from '../../../ui';

// WEB-006: sample data unless the live flag is set; with the demo host's address too, the figures come from that host. The view is rebuilt for every tenant, role set and session.
export default function ReportsPage() {
  const { session } = useSession();
  if (session.status !== 'ready') return null;
  return (
    <ReportsMessages>
      <Page key={identityOf(session.claims)} claims={session.claims} />
    </ReportsMessages>
  );
}

function Page({ claims }: { claims: SessionClaims }) {
  return liveDataEnabled() ? <LivePage /> : <SamplePage claims={claims} />;
}

function SamplePage({ claims }: { claims: SessionClaims }) {
  const t = useTranslations('reports');
  const demo = demoStoreEnabled();
  const td = useTranslations();
  const port = useMemo(() => fakePort(claims.roles), [claims]);
  if (!demo) return <ReportsView port={port} notice={t('sampleNotice')} />;
  return (
    <ReportsView
      port={port}
      notice={td('records.demo.reportsNote')}
      after={(result) => {
        const period = result.rows.find((r) => r.metric_id === 'sales.revenue')?.params.period;
        return period ? <DraftOrdersLine scope={claims.tenantId} period={period} /> : null;
      }}
    />
  );
}

function LivePage() {
  const t = useTranslations('reports');
  const live = liveServices();
  const { port, denied } = useListDenied(() => (live ? createDemoReportsPort(live) : createHttpReportsPort()));
  // After mount: the page is prerendered, and the month list must be the browser's, not the build's.
  const [periods, setPeriods] = useState<ReadonlyArray<PeriodOption>>();
  useEffect(() => setPeriods(recentPeriods(new Date())), []);
  if (denied) {
    return (
      <section className={styles.page} aria-labelledby="reports-title">
        <h1 id="reports-title" className={styles.heading}>{t('title')}</h1>
        <Alert tone="danger" title={t('errors.title')}>
          <p>{t('errors.denied')}</p>
        </Alert>
      </section>
    );
  }
  return periods ? <ReportsView port={port} periods={periods} notice={live ? t('sampleNotice') : undefined} /> : null;
}
