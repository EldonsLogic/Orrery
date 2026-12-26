'use client';

// Host side of the marketing screens: the caller comes from the session claims, as on the record screens.
import { useLocale, useTranslations } from 'next-intl';
import { callerOf } from '../../lib/session';
import { useSession } from '../shell/SessionProvider';
import { Spinner } from '../../ui';
import { consentRecords, maySee, sampleFor, segmentsFor } from './fixture';
import { CampaignList, CampaignRecord, Consent, SegmentList } from './MarketingViews';

export type MarketingScreenProps = { view: 'campaigns' | 'segments' | 'consent' } | { view: 'campaign'; id: string };

export function MarketingScreen(props: MarketingScreenProps) {
  const { session } = useSession();
  const t = useTranslations('marketing');
  const { campaigns } = sampleFor(useLocale());
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const { roleIds } = callerOf(session.claims);
  const allowed = maySee(roleIds);
  switch (props.view) {
    case 'campaigns':
      return <CampaignList allowed={allowed} rows={campaigns} />;
    case 'campaign':
      return <CampaignRecord allowed={allowed} id={props.id} />;
    case 'segments':
      return <SegmentList allowed={allowed} rows={segmentsFor(roleIds)} />;
    case 'consent':
      return <Consent allowed={allowed} records={consentRecords} />;
  }
}
