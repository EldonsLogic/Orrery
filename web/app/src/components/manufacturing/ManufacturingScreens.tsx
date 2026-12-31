'use client';

// Host side of the manufacturing screens: the table of pages says who opens one (access/pages.ts).
import { useTranslations } from 'next-intl';
import { useOpens, useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { boms, workOrders } from './fixture';
import { BomList, BomRecord, WorkOrderList, WorkOrderRecord } from './ManufacturingViews';

export type ManufacturingScreenProps = { view: 'workOrders' | 'boms' } | { view: 'workOrder' | 'bom'; id: string };

export function ManufacturingScreen(props: ManufacturingScreenProps) {
  const { session } = useSession();
  const opens = useOpens();
  const t = useTranslations('manufacturing');
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const allowed = opens(props.view === 'bom' || props.view === 'boms' ? '/manufacturing/boms/' : '/manufacturing/');
  switch (props.view) {
    case 'workOrders':
      return <WorkOrderList allowed={allowed} rows={workOrders} />;
    case 'boms':
      return <BomList allowed={allowed} rows={boms} />;
    case 'workOrder':
      return <WorkOrderRecord allowed={allowed} id={props.id} />;
    case 'bom':
      return <BomRecord allowed={allowed} id={props.id} />;
  }
}
