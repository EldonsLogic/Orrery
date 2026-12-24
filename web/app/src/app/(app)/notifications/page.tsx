import { notFound } from 'next/navigation';
import { Notifications } from '../../../components/samples/Notifications';
import { onlineDemo } from '../../../lib/live';

/** What waits for the judge, in the online judge demo (WEB-062). The product itself has no such page. */
export default function NotificationsPage() {
  if (!onlineDemo()) notFound();
  return <Notifications />;
}
