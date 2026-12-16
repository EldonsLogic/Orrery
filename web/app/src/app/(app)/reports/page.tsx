'use client';

import { useMemo } from 'react';
import { useTranslations } from 'next-intl';
import { fakePort } from '../../../reports/fixture';
import { createHttpReportsPort } from '../../../reports/httpPort';
import { identityOf, liveDataEnabled, recentPeriods } from '../../../lib/liveData';
import type { SessionClaims } from '../../../lib/session';
import { useSession } from '../../../components/shell/SessionProvider';
import { ReportsMessages, ReportsView } from '../../../components/reports/ReportsView';

// WEB-006: sample data unless the live flag is set. The view is rebuilt for every tenant, role set and session.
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
  const t = useTranslations('reports');
  const live = liveDataEnabled();
  const port = useMemo(() => (live ? createHttpReportsPort() : fakePort(claims.roles)), [live, claims]);
  const periods = useMemo(() => (live ? recentPeriods(new Date()) : undefined), [live]);
  return <ReportsView port={port} periods={periods} notice={live ? undefined : t('sampleNotice')} />;
}
