import { notFound } from 'next/navigation';
import { ApprovalsScreen } from '../../../components/approvals/ApprovalsScreen';
import { onlineDemo } from '../../../lib/live';

/** The approvals of the online judge demo's practice company (WEB-062). The product itself has no such page. */
export default function ApprovalsPage() {
  if (!onlineDemo()) notFound();
  return <ApprovalsScreen />;
}
