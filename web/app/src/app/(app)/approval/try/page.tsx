'use client';

import { notFound } from 'next/navigation';
import { TryPlanPage } from '../../../../approval/TryPlanPage';
import { liveServices } from '../../../../lib/live';

// WEB-062: who must approve an order, a discount or a purchase order, asked of the approved plan. Only against a host that
// holds such a plan; the sample build has none.
export default function TryPage() {
  const live = liveServices();
  if (!live) notFound();
  return <TryPlanPage services={live} />;
}
