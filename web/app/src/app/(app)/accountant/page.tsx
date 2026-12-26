import { notFound } from 'next/navigation';
import { onlineDemo } from '../../../lib/live';
import { AccountantView } from '../../../practice-tools/AccountantView';

/** The accountant's view of the online judge demo (WEB-062). The other builds have none. */
export default function AccountantPage() {
  if (!onlineDemo()) notFound();
  return <AccountantView />;
}
