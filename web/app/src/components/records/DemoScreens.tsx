'use client';

// WEB-062: the record screens of the shell's RecordScreens, with this tab's demo records added when the demo is on.
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { callerOf } from '../../lib/session';
import { demoData, demoStoreEnabled } from '../../records/demoStore';
import { fixtureData } from '../../records/fixture/rows';
import type { RecordsData } from '../../records/types';
import { useSession } from '../shell/SessionProvider';
import { Alert } from '../../ui';
import { ExportDialog } from './ExportDialog';
import { ImportWizard } from './ImportWizard';
import { RecordForm } from './RecordForm';
import { RecordList, RecordListSkeleton } from './RecordList';

/** Undefined until read: sessionStorage exists only in the browser, and the form takes its values once, on mount. */
function useRecords(tenantId: string | undefined): RecordsData | undefined {
  const demo = demoStoreEnabled();
  const [data, setData] = useState<{ tenantId: string; data: RecordsData }>();
  useEffect(() => {
    if (demo && tenantId) setData({ tenantId, data: demoData(fixtureData, tenantId) });
  }, [demo, tenantId]);
  if (!demo) return fixtureData;
  return data && data.tenantId === tenantId ? data.data : undefined;
}

function Note() {
  const t = useTranslations('records.demo');
  return demoStoreEnabled() ? <Alert tone="info">{t('note')}</Alert> : null;
}

export function RecordListScreen({ entityId }: { entityId: string }) {
  const { session } = useSession();
  const data = useRecords(session.status === 'ready' ? session.claims.tenantId : undefined);
  if (session.status !== 'ready' || !data) return <RecordListSkeleton />;
  return (
    <>
      <Note />
      <RecordList data={data} entityId={entityId} caller={callerOf(session.claims)} />
    </>
  );
}

export function RecordFormScreen({ entityId, recordId }: { entityId: string; recordId?: string }) {
  const { session } = useSession();
  const tenantId = session.status === 'ready' ? session.claims.tenantId : undefined;
  const data = useRecords(tenantId);
  if (session.status !== 'ready' || !data) return null;
  return (
    <>
      <Note />
      <RecordForm key={`${tenantId}/${recordId ?? 'new'}`} data={data} entityId={entityId} caller={callerOf(session.claims)} recordId={recordId} scope={tenantId} />
    </>
  );
}

/** Import and export for the person who is signed in, like the list they come from. Both work inside the browser. */
export function RecordImportScreen({ entityId }: { entityId: string }) {
  const { session } = useSession();
  return session.status === 'ready' ? <ImportWizard data={fixtureData} entityId={entityId} caller={callerOf(session.claims)} /> : null;
}

export function RecordExportScreen({ entityId }: { entityId: string }) {
  const { session } = useSession();
  return session.status === 'ready' ? <ExportDialog data={fixtureData} entityId={entityId} caller={callerOf(session.claims)} /> : null;
}
