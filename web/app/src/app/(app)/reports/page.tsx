'use client';

import Link from 'next/link';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { demoStoreEnabled } from '../../../records/demoStore';
import { fakePort } from '../../../reports/fixture';
import { createDemoReportsPort, createPracticeReportsPort } from '../../../reports/demoPort';
import { practiceOn, type Figures } from '../../../home/practice';
import { PracticeLabels } from '../../../home/PracticeLabels';
import { tablesOf, waitingOf, withoutOf } from '../../../home/practiceParts';
import { BrokenPart, Beside, MadeUp, PracticeNotice, PracticeTables } from '../../../components/practice/PracticeParts';
import partStyles from '../../../components/practice/PracticeParts.module.css';
import { inLocale } from '../../../components/practice/words';
import { PracticeState, usePracticeFigures } from '../../../home/PracticeState';
import { DraftOrdersLine } from '../../../components/records/DraftOrdersLine';
import { createHttpReportsPort } from '../../../reports/httpPort';
import { liveServices, onlineDemo, type LiveServices } from '../../../lib/live';
import { identityOf, liveDataEnabled, recentPeriods, useListDenied } from '../../../lib/liveData';
import type { SessionClaims } from '../../../lib/session';
import { useSession } from '../../../components/shell/SessionProvider';
import { opensReport } from '../../../access/pages';
import { ReportsMessages, ReportsView } from '../../../components/reports/ReportsView';
import practiceStyles from '../../../components/practice/Practice.module.css';
import styles from '../../../components/reports/Reports.module.css';
import type { PeriodOption, ReportParams, ReportResult, ReportsPort, ResultRow } from '../../../reports/types';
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
  const locale = useLocale() as 'en' | 'ar';
  const [fresh, setFresh] = useState(data);
  const port = useMemo(() => createPracticeReportsPort(data, setFresh), [data]);
  const periods = useMemo(() => [data.period], [data]);
  const { reports, tables, without, waiting } = fresh.reports;
  const missing = withoutOf(without);
  // An older answer names no report it leaves out, so it claims nothing about the rest.
  const which =
    missing === undefined ? tp('everyReport')
    : missing === 'broken' ? null
    : missing.length === 0 ? tp('allReports')
    : tp('someReports', { shown: reports.length, total: reports.length + missing.length, names: new Intl.ListFormat(locale).format(missing.map((m) => `\u2068${inLocale(m, locale)}\u2069`)) });
  const broken = (id: string) => waitingOf(waiting, id) === 'broken';
  const beside = (result: ReportResult, row: ResultRow) => {
    const found = waitingOf(waiting, result.report_id);
    return (
      <>
        <MadeUp metric={row.metric_id} vat={fresh.vatRegistered} />
        {found && found !== 'broken' ? <Beside amount={found[row.metric_id]} currency={row.currency} /> : null}
      </>
    );
  };
  const after = (result: ReportResult) => {
    const found = tablesOf(tables, result.report_id, fresh.names);
    const party = result.rows.some((r) => r.metric_id === 'finance.receivables_total') ? 'customers' : result.rows.some((r) => r.metric_id === 'finance.payables_total') ? 'suppliers' : null;
    return (
      <>
        {broken(result.report_id) ? <BrokenPart /> : null}
        {/* An older answer has no tables at all; a newer one leaves them out of an aging report only when nothing is owed. */}
        {party && found === undefined ? <p className={styles.muted}>{tables === undefined ? tp('aging') : tp(`nothingOwed.${party}`)}</p> : null}
        <PracticeTables found={found} currency={fresh.currency} vat={fresh.vatRegistered} asOf={fresh.period.as_of} />
        {party === 'customers' && practiceOn('/reminders/') ? (
          <p className={styles.muted}>{tp.rich('remind', { link: (c) => <Link href="/reminders/" className={practiceStyles.inlineLink}>{c}</Link> })}</p>
        ) : null}
      </>
    );
  };
  return (
    <ReportsView
      port={port}
      periods={periods}
      notice={<><PracticeNotice count={fresh.waiting} more={which ?? undefined} />{which === null ? <BrokenPart /> : null}</>}
      chosen={partStyles.chosen}
      beside={beside}
      after={after}
    />
  );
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
  const { access } = useSession();
  // The sample stands in for the server: it lists and runs the reports that the table opens (access/pages.ts).
  const port = useMemo(() => {
    const all = fakePort();
    const mine = async () => (await all.list()).filter((r) => opensReport(access.plan, claims.roles, r));
    return { ...all, list: mine, run: async (id: string, params: ReportParams) => ((await mine()).some((r) => r.id === id) ? all.run(id, params) : { ok: false as const, code: 'RPT-005' as const }) };
  }, [access.plan, claims]);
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
          <span hidden data-page-state="error" />
          <p>{t('errors.denied')}</p>
        </Alert>
      </section>
    );
  }
  return periods ? <ReportsView port={port} periods={periods} notice={notice} after={after} /> : null;
}
