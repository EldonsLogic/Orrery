import type { ReactNode } from 'react';
import { DemoArea } from '../../demo/DemoArea';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { StaffFrame } from '../console/ConsoleShell';
import { BrandLockup } from './BrandLockup';

/**
 * The staff console in the online judge demo (WEB-062): inside the demo's own frame, so it keeps the whole menu, with the strip
 * that marks our team's own area. Its data is made up.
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
