import type { ReactNode } from 'react';
import { AppShell } from '../../components/shell/AppShell';
import { PageGate } from '../../components/shell/PageGate';
import { SessionProvider } from '../../components/shell/SessionProvider';
import { DemoArea } from '../../demo/DemoArea';
import { onlineDemo } from '../../lib/live';
import { BrandLockup } from '../../components/shell/BrandLockup';

// The authenticated area (WEB-003). The route group adds no URL segment. Static export (ADR-0022):
// the session is client-side, so the real sign-in check also lives in the browser and the gateway,
// never in this file.
export default function AppLayout({ children }: { children: ReactNode }) {
  // The demo asks for its own session first (DemoGate in DemoArea.tsx); a demo build without that check fails (web/scripts/check-demo-gate.mjs).
  if (onlineDemo()) {
    return <DemoArea brand={<BrandLockup />}>{children}</DemoArea>;
  }
  return (
    <SessionProvider>
      <AppShell brand={<BrandLockup />}>
        {/* The one guard on every address of this group (WEB-011). The demo above serves its own page list. */}
        <PageGate>{children}</PageGate>
      </AppShell>
    </SessionProvider>
  );
}
