'use client';

import { useTranslations } from 'next-intl';
import { fakePort, fixtureUncoveredReview } from '../../../../approval/fixture';
import { Alert } from '../../../../ui';
import { OwnerApprovalView } from '../../../../components/approval/OwnerApprovalView';
import styles from '../../../../components/approval/Approval.module.css';

const port = fakePort();

// WEB-052: the same approval screen for a Blueprint the build state refused (BS-018). Fixture and a fake port only.
export default function ApprovalBlockedPage() {
  const t = useTranslations('ownerApproval');
  return (
    <div className={styles.route}>
      <Alert tone="info" title={t('ui.sampleNotice')} />
      <OwnerApprovalView view={fixtureUncoveredReview} port={port} />
    </div>
  );
}
