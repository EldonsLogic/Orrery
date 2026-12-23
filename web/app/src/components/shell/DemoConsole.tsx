'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { demoSession } from '../../demo/api';
import { DemoNotice } from '../../demo/DemoArea';
import demo from '../../demo/Demo.module.css';
import { Alert } from '../../ui';
import { ConsoleProvider } from '../console/ConsoleProvider';
import { ConsoleShell } from '../console/ConsoleShell';
import { LoadingMark } from '../marks/LoadingMark';
import { GroupNotice } from './GroupNotice';
import styles from './Shell.module.css';

/**
 * The staff console in the online judge demo (WEB-062, ADR-0141): it has its own frame, so it asks for the same sign-in
 * as the demo area (demo/DemoArea) and shows the same notice, then its own line. The console's data is made up.
 */
export function DemoConsole({ children }: { children: ReactNode }) {
  const t = useTranslations('demo');
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  useEffect(() => {
    const abort = new AbortController();
    void demoSession(abort.signal).then((s) => {
      if (abort.signal.aborted) return;
      if (s && !s.signedIn) window.location.replace('/demo/');
      else setState(s ? 'ready' : 'error');
    });
    return () => abort.abort();
  }, []);
  if (state !== 'ready') {
    return (
      <main className={demo.loading}>
        {state === 'loading' ? <LoadingMark label={t('loading')} /> : <Alert tone="danger" title={t('error')} />}
      </main>
    );
  }
  return (
    <ConsoleProvider>
      <ConsoleShell>
        <div className={styles.consoleNotices}>
          <DemoNotice />
          <GroupNotice />
        </div>
        {children}
      </ConsoleShell>
    </ConsoleProvider>
  );
}
