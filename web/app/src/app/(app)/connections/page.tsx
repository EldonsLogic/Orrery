import { notFound } from 'next/navigation';
import { Connections } from '../../../components/samples/Cases';
import { onlineDemo } from '../../../lib/live';

/** The send checks of email and messages, in the online judge demo (WEB-062). The product itself has no such page. */
export default function ConnectionsPage() {
  if (!onlineDemo()) notFound();
  return <Connections />;
}
