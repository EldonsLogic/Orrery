import type { ReactNode } from 'react';
import { AppShell } from '../../components/shell/AppShell';
import { SessionProvider } from '../../components/shell/SessionProvider';
import { DemoArea } from '../../demo/DemoArea';
import { onlineDemo } from '../../lib/live';
import { BrandLockup } from '../../components/shell/BrandLockup';
import { GroupNotice } from '../../components/shell/GroupNotice';

// The authenticated area (WEB-003). The route group adds no URL segment. Static export (ADR-0022):
// the session is client-side, so the real sign-in check also lives in the browser and the gateway,
// never in this file.
export default function AppLayout({ children }: { children: ReactNode }) {
  if (onlineDemo()) {
    return (
      <DemoArea brand={<BrandLockup />}>
        <GroupNotice />
        {children}
      </DemoArea>
    );
  }
  return (
    <SessionProvider>
      <AppShell brand={<BrandLockup />}>{children}</AppShell>
    </SessionProvider>
  );
}
