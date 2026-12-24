'use client';

import Link from 'next/link';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { demoStoreEnabled } from '../../../records/demoStore';
import { fakePort } from '../../../reports/fixture';
import { createDemoReportsPort, createPracticeReportsPort } from '../../../reports/demoPort';
import { practiceOn, type Figures } from '../../../home/practice';
import { PracticeLabels } from '../../../home/PracticeLabels';
import { PracticeState, usePracticeFigures } from '../../../home/PracticeState';
import { WaitingCall } from '../../../components/practice/WaitingCall';
import { DraftOrdersLine } from '../../../components/records/DraftOrdersLine';
import { createHttpReportsPort } from '../../../reports/httpPort';
import { liveServices, onlineDemo, type LiveServices } from '../../../lib/live';
import { identityOf, liveDataEnabled, recentPeriods, useListDenied } from '../../../lib/liveData';
import type { SessionClaims } from '../../../lib/session';
import { useSession } from '../../../components/shell/SessionProvider';
import { ReportsMessages, ReportsView } from '../../../components/reports/ReportsView';
import practiceStyles from '../../../components/practice/Practice.module.css';
import styles from '../../../components/reports/Reports.module.css';
import type { PeriodOption, ReportResult, ReportsPort } from '../../../reports/types';
import { Alert } from '../../../ui';

// WEB-006: sample data by default. With the demo host's address the figures come from that host; the live flag is for the
// gateway. The view is rebuilt for every tenant, role set and session.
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
  const live = liveServices();
  if (practiceOn('/reports/')) return <PracticePage />;
  // The online judge demo serves no report route, so it shows the sample figures (WEB-062).
  if (live && !live.online) return <DemoLivePage claims={claims} live={live} />;
  return liveDataEnabled() ? <LivePage create={createHttpReportsPort} /> : <SamplePage claims={claims} />;
}

/** WEB-062: the reports of the judge's practice company, for its one month. */
function PracticePage() {
  const t = useTranslations('reports');
  const { state, retry } = usePracticeFigures(true);
  if (state.kind === 'ready') {
    return (
      <PracticeLabels ns="reports">
        <PracticeReports data={state.data} />
      </PracticeLabels>
    );
  }
  return (
    <section className={styles.page} aria-labelledby="reports-title">
      <h1 id="reports-title" className={styles.heading}>{t('title')}</h1>
      <PracticeState state={state} retry={retry} />
    </section>
  );
}

function PracticeReports({ data }: { data: Figures }) {
  const tp = useTranslations('practiceHome');
  const [fresh, setFresh] = useState(data);
  const port = useMemo(() => createPracticeReportsPort(data, setFresh), [data]);
  const periods = useMemo(() => [data.period], [data]);
  const aging = (result: ReportResult) =>
    result.rows.some((r) => r.metric_id.endsWith('_total')) ? <p className={styles.muted}>{tp.rich('aging', { link: (c) => <Link href="/reminders/" className={practiceStyles.inlineLink}>{c}</Link> })}</p> : null;
  return <ReportsView port={port} periods={periods} notice={<><WaitingCall count={fresh.waiting} /><p className={styles.muted}>{tp('everyReport')}</p></>} after={aging} />;
}

/** This tab's draft orders for the month of the sales figure on screen (WEB-062). */
const draftLine = (scope: string) => (result: ReportResult) => {
  const period = result.rows.find((r) => r.metric_id === 'sales.revenue')?.params.period;
  return period ? <DraftOrdersLine scope={scope} period={period} /> : null;
};

function DemoLivePage({ claims, live }: { claims: SessionClaims; live: LiveServices }) {
  const t = useTranslations();
  return <LivePage create={() => createDemoReportsPort(live)} notice={t('records.demo.liveReportsNote')} after={draftLine(claims.tenantId)} />;
}

function SamplePage({ claims }: { claims: SessionClaims }) {
  const t = useTranslations('reports');
  const demo = demoStoreEnabled();
  const td = useTranslations();
  const port = useMemo(() => fakePort(claims.roles), [claims]);
  if (!demo) return <ReportsView port={port} notice={onlineDemo() ? undefined : t('sampleNotice')} />;
  return <ReportsView port={port} notice={td('records.demo.reportsNote')} after={draftLine(claims.tenantId)} />;
}

function LivePage({ create, notice, after }: { create: () => ReportsPort; notice?: string; after?: (result: ReportResult) => ReactNode }) {
  const t = useTranslations('reports');
  const { port, denied } = useListDenied(create);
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
  return periods ? <ReportsView port={port} periods={periods} notice={notice} after={after} /> : null;
}
