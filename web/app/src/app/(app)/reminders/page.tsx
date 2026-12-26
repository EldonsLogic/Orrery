import { notFound } from 'next/navigation';
import { ReminderCard } from '../../../components/practice/ReminderCard';
import { onlineDemo } from '../../../lib/live';

/** The payment reminders of the online judge demo's practice company (WEB-062). The product itself has no such page. */
export default function RemindersPage() {
  if (!onlineDemo()) notFound();
  return <ReminderCard heading="h1" />;
}
