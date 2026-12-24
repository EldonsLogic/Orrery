import { notFound } from 'next/navigation';
import { Memory } from '../../../components/samples/Cases';
import { onlineDemo } from '../../../lib/live';

/** Memory and masked text, in the online judge demo (WEB-062). The product itself has no such page. */
export default function MemoryPage() {
  if (!onlineDemo()) notFound();
  return <Memory />;
}
