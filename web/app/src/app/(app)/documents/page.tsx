import { notFound } from 'next/navigation';
import { DocumentSamples } from '../../../components/samples/DocumentSamples';
import { onlineDemo } from '../../../lib/live';

/** The tax invoice and receipt, in the online judge demo (WEB-062). The product itself has no such page. */
export default function DocumentSamplesPage() {
  if (!onlineDemo()) notFound();
  return <DocumentSamples />;
}
