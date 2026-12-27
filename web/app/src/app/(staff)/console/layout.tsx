import type { ReactNode } from 'react';
import { ConsoleProvider } from '../../../components/console/ConsoleProvider';
import { ConsoleShell } from '../../../components/console/ConsoleShell';
import { DemoConsole } from '../../../components/shell/DemoConsole';
import { onlineDemo } from '../../../lib/live';

// Staff-only back office (PLT-012). Own route group, own session: it never shares the customer
// SessionProvider. Static export (ADR-0022): the real staff-realm check lives in the gateway and
// identity, never in this file; this layout only renders what the session view-model allows.
export default function ConsoleLayout({ children }: { children: ReactNode }) {
  if (onlineDemo()) return <DemoConsole>{children}</DemoConsole>;
  return (
    <ConsoleProvider>
      <ConsoleShell>{children}</ConsoleShell>
    </ConsoleProvider>
  );
}
