'use client';

import { fixtureReview } from '../../../approval/fixture';
import { LandOnPart } from '../../../approval/LandOnPart';
import { LiveApproval } from '../../../approval/LiveApproval';
import { liveServices } from '../../../lib/live';
import { SampleApproval } from '../../../components/approval/SampleApproval';

// WEB-027: fixture and a fake port by default. With NEXT_PUBLIC_SERVICES_URL (WEB-062, local demo) the review comes from
// the demo host, and each decision goes back to it with a fresh code from the owner's authenticator app (ADR-0133).
export default function ApprovalPage() {
  const live = liveServices();
  if (live) return <><LandOnPart /><LiveApproval services={live} /></>;
  return <SampleApproval view={fixtureReview} />;
}
