import { notFound } from 'next/navigation';
import { FileCheck } from '../../../components/samples/FileCheck';
import { onlineDemo } from '../../../lib/live';

/** The file check, in the online judge demo (WEB-062). The product itself has no such page. */
export default function FileCheckPage() {
  if (!onlineDemo()) notFound();
  return <FileCheck />;
}
