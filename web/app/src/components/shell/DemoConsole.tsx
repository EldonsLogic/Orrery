import type { ReactNode } from 'react';
import { DemoArea } from '../../demo/DemoArea';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { StaffFrame } from '../console/ConsoleShell';
import { BrandLockup } from './BrandLockup';

/**
 * The staff console in the online judge demo (WEB-062, ADR-0141): inside the demo's own frame, so it stands behind the same
 * sign-in check, shows the same notice and keeps the whole menu, with the strip that marks our team's own area. Its data is
 * made up.
 */
export function DemoConsole({ children }: { children: ReactNode }) {
  return (
    <DemoArea brand={<BrandLockup />}>
      <ConsoleProvider>
        <StaffFrame>{children}</StaffFrame>
      </ConsoleProvider>
    </DemoArea>
  );
}
