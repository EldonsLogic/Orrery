'use client';

// Host side of the manufacturing screens: the caller comes from the session claims, as on the record screens.
import { useTranslations } from 'next-intl';
import { callerOf } from '../../lib/session';
import { useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { boms, maySee, workOrders } from './fixture';
import { BomList, BomRecord, WorkOrderList, WorkOrderRecord } from './ManufacturingViews';

export type ManufacturingScreenProps = { view: 'workOrders' | 'boms' } | { view: 'workOrder' | 'bom'; id: string };

export function ManufacturingScreen(props: ManufacturingScreenProps) {
  const { session } = useSession();
  const t = useTranslations('manufacturing');
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const allowed = maySee(callerOf(session.claims).roleIds);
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
