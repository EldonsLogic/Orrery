import type { Metadata } from 'next';
import { PlatformBrand } from '../../components/auth/PlatformBrand';
import { DemoSignIn } from '../../demo/DemoSignIn';

export const metadata: Metadata = { robots: { index: false, follow: false } };

/** Sign-in of the online judge demo (WEB-062, ADR-0140). Off unless NEXT_PUBLIC_DEMO_ONLINE=1. */
export default function DemoPage() {
  return <DemoSignIn brand={<PlatformBrand />} />;
}
