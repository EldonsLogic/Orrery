'use client';

import { useTranslations } from 'next-intl';
import { fakePort, ofCompany } from '../../approval/fixture';
import type { ReviewModel } from '../../approval/types';
import { Alert } from '../../ui';
import { useSession } from '../shell/SessionProvider';
import { OwnerApprovalView } from './OwnerApprovalView';
import styles from './Approval.module.css';

const port = fakePort();

/** A made-up review, under the name of the company that is open. */
export function SampleApproval({ view }: { view: ReviewModel }) {
  const t = useTranslations('ownerApproval');
  const { session } = useSession();
  if (session.status !== 'ready') return null;
  const { claims, memberships } = session;
  return (
    <div className={styles.route}>
      <Alert tone="info" title={t('ui.sampleNotice')} />
      <OwnerApprovalView key={claims.tenantId} view={ofCompany(view, memberships.find((m) => m.tenantId === claims.tenantId)?.name ?? '')} port={port} />
    </div>
  );
}
