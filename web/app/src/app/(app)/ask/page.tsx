import { notFound } from 'next/navigation';
import { AskPanel } from '../../../components/practice/AskPanel';
import { onlineDemo } from '../../../lib/live';

/** Questions to the online judge demo's practice company (WEB-062). The product itself answers in the chat. */
export default function AskPage() {
  if (!onlineDemo()) notFound();
  return <AskPanel />;
}
