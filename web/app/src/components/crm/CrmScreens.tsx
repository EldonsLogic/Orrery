'use client';

// Host side of the CRM screens: the caller comes from the session claims, as on the record screens.
import { callerOf } from '../../lib/session';
import { useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { useTranslations } from 'next-intl';
import { leads, maySee, opportunities } from './fixture';
import { LeadList, LeadRecord, OpportunityRecord, Pipeline } from './CrmViews';

export type CrmScreenProps = { view: 'pipeline' | 'leads' } | { view: 'lead' | 'opportunity'; id: string };

export function CrmScreen(props: CrmScreenProps) {
  const { session } = useSession();
  const t = useTranslations('crm');
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const allowed = maySee(callerOf(session.claims).roleIds);
  switch (props.view) {
    case 'pipeline':
      return <Pipeline allowed={allowed} rows={opportunities} />;
    case 'leads':
      return <LeadList allowed={allowed} rows={leads} />;
    case 'lead':
      return <LeadRecord allowed={allowed} id={props.id} />;
    case 'opportunity':
      return <OpportunityRecord allowed={allowed} id={props.id} />;
  }
}
