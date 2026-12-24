import { notFound } from 'next/navigation';
import { Controls } from '../../../../components/samples/Cases';
import { onlineDemo } from '../../../../lib/live';

/** The platform's own controls, in the online judge demo (WEB-062). The product itself has no such page. */
export default function ControlsPage() {
  if (!onlineDemo()) notFound();
  return <Controls />;
}
