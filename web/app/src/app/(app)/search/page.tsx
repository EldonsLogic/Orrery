import { notFound } from 'next/navigation';
import { onlineDemo } from '../../../lib/live';
import { RoleSearch } from '../../../practice-tools/RoleSearch';

/** Search as one role in the practice company of the online judge demo (WEB-062). The other builds have none. */
export default function SearchPage() {
  if (!onlineDemo()) notFound();
  return <RoleSearch />;
}
