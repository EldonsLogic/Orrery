import { notFound } from 'next/navigation';
import { PracticeScreen } from '../../../components/practice/PracticeScreen';
import { onlineDemo } from '../../../lib/live';

/** The practice company of the online judge demo (WEB-062). The product itself has no such page. */
export default function PracticePage() {
  if (!onlineDemo()) notFound();
  return <PracticeScreen />;
}
