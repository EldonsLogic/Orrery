import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { PlatformBrand } from '../../components/auth/PlatformBrand';
import { DemoSignIn } from '../../demo/DemoSignIn';
import { onlineDemo } from '../../lib/live';

export const metadata: Metadata = { robots: { index: false, follow: false } };

/** Sign-in of the online judge demo (WEB-062, ADR-0141). The product has no such page. */
export default function DemoPage() {
  if (!onlineDemo()) notFound();
  return <DemoSignIn brand={<PlatformBrand />} />;
}
