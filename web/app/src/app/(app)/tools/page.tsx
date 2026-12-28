import { notFound } from 'next/navigation';
import { onlineDemo } from '../../../lib/live';
import { ToolList } from '../../../practice-tools/ToolList';

/** What the assistant may do in the plan of the online judge demo (WEB-062). The other builds have none. */
export default function ToolsPage() {
  if (!onlineDemo()) notFound();
  return <ToolList />;
}
