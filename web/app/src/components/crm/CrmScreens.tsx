'use client';

// Host side of the CRM screens: the caller comes from the session claims, as on the record screens.
import { callerOf } from '../../lib/session';
import { useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { useLocale, useTranslations } from 'next-intl';
import { hiddenFor, maySee, sampleFor } from './fixture';
import { LeadList, LeadRecord, OpportunityRecord, Pipeline } from './CrmViews';

export type CrmScreenProps = { view: 'pipeline' | 'leads' } | { view: 'lead' | 'opportunity'; id: string };

export function CrmScreen(props: CrmScreenProps) {
  const { session } = useSession();
  const t = useTranslations('crm');
  const { leads, opportunities } = sampleFor(useLocale());
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const { roleIds } = callerOf(session.claims);
  const allowed = maySee(roleIds);
  switch (props.view) {
    case 'pipeline':
      return <Pipeline allowed={allowed} rows={opportunities} />;
    case 'leads':
      return <LeadList allowed={allowed} rows={leads} />;
    case 'lead':
      return <LeadRecord allowed={allowed} hidden={hiddenFor('lead', roleIds)} id={props.id} />;
    case 'opportunity':
      return <OpportunityRecord allowed={allowed} hidden={hiddenFor('opportunity', roleIds)} id={props.id} />;
  }
}
