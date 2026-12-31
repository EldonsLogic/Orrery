'use client';

import { fixtureUncoveredReview } from '../../../../approval/fixture';
import { SampleApproval } from '../../../../components/approval/SampleApproval';

// WEB-052: the same approval screen for a Blueprint the build state refused (BS-018). Fixture and a fake port only.
export default function ApprovalBlockedPage() {
  return <SampleApproval view={fixtureUncoveredReview} />;
}
