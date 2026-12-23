import type { ReactNode } from 'react';
import { DemoGate, DemoNotice } from '../../demo/DemoArea';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { ConsoleShell } from '../console/ConsoleShell';
import { GroupNotice } from './GroupNotice';
import styles from './Shell.module.css';

/**
 * The staff console in the online judge demo (WEB-062, ADR-0141): it has its own frame, so it stands behind the same
 * sign-in check as the product's screens and shows the same notice, then its own line. The console's data is made up.
 */
export function DemoConsole({ children }: { children: ReactNode }) {
  return (
    <DemoGate>
      <ConsoleProvider>
        <ConsoleShell>
          <div className={styles.consoleNotices}>
            <DemoNotice />
            <GroupNotice />
          </div>
          {children}
        </ConsoleShell>
      </ConsoleProvider>
    </DemoGate>
  );
}
