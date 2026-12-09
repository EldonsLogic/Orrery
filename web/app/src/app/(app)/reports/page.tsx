'use client';

import { useTranslations } from 'next-intl';
import { fakePort } from '../../../reports/fixture';
import { ReportsMessages, ReportsView } from '../../../components/reports/ReportsView';

const port = fakePort();

// WEB-006: fixtures and a fake port only. Not wired to the live host; no nav link yet.
export default function ReportsPage() {
  return (
    <ReportsMessages>
      <Page />
    </ReportsMessages>
  );
}

function Page() {
  const t = useTranslations('reports');
  return <ReportsView port={port} notice={t('sampleNotice')} />;
}
