import { Suspense } from 'react';
import { notFound } from 'next/navigation';
import { PlanRecordsPage } from '../../../components/records/DemoScreens';
import { RecordListSkeleton } from '../../../components/records/RecordList';
import styles from '../../../components/records/Records.module.css';
import { onlineDemo } from '../../../lib/live';

/** The records of the online judge demo (WEB-062): one built page for every type and record of the judge's plan. The product has no such page. */
export default function RecordsPage() {
  if (!onlineDemo()) notFound();
  return (
    <div className={styles.page}>
      <Suspense fallback={<RecordListSkeleton />}>
        <PlanRecordsPage />
      </Suspense>
    </div>
  );
}
