'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { AppShell } from '../components/shell/AppShell';
import { GroupNotice } from '../components/shell/GroupNotice';
import { SessionProvider } from '../components/shell/SessionProvider';
import { LoadingMark } from '../components/marks/LoadingMark';
import { Alert, Button, Icon } from '../ui';
import type { SessionState } from '../lib/session';
import { forgetVisit } from '../records/planData';
import { demoLeave, demoSession } from './api';
import styles from './Demo.module.css';

// What the screens read to draw themselves for an owner. It grants nothing: the service decides from the cookie alone.
const OWNER: SessionState = {
  status: 'ready',
  displayName: '',
  claims: { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 },
  memberships: [{ tenantId: 'demo', name: '', status: 'active' }],
};

/**
 * The block above every demo screen: one short line that this is a demo, with what is kept, for how long and where to get
 * help under "More", with Sign out; Start again; then the line that says whose data the page shows. Both ask once more first.
 */
export function DemoNotice() {
  const t = useTranslations('demo');
  const [step, setStep] = useState<'closed' | 'ask' | 'busy' | 'error'>('closed');
  const [what, setWhat] = useState<'restart' | 'signOut'>('restart');
  const keep = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (step === 'ask') keep.current?.focus();
  }, [step]);
  const ask = (next: typeof what) => {
    setWhat(next);
    setStep('ask');
  };
  const leave = async () => {
    setStep('busy');
    if (!(await demoLeave(what === 'restart' ? 'restart' : 'sign-out'))) setStep('error');
    else {
      forgetVisit();
      window.location.assign(what === 'restart' ? '/chat/' : '/demo/');
    }
  };
  return (
    <div className={styles.block}>
      <div className={styles.notice}>
        <details className={styles.words}>
          <summary>
            {t('short')} <span className={styles.more}><span className={styles.moreWord}>{t('more')}</span><Icon name="chevronDown" size="sm" /></span>
          </summary>
          <p>{t('notice')}</p>
          <p>{t.rich('help', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}</p>
          <p>
            {t('signOut.why')}{' '}
            <Button variant="ghost" size="sm" disabled={step !== 'closed'} onClick={() => ask('signOut')}>
              {t('signOut.open')}
            </Button>
          </p>
        </details>
        {step === 'closed' ? (
          <Button variant="secondary" size="sm" onClick={() => ask('restart')}>
            {t('restart.open')}
          </Button>
        ) : (
          <div role="group" aria-labelledby="demo-restart" className={styles.actions}>
            <p id="demo-restart" role={step === 'error' ? 'alert' : undefined}>
              {t(step === 'error' ? 'restart.error' : `${what}.ask`)}
            </p>
            <Button variant="danger" size="sm" loading={step === 'busy'} onClick={() => void leave()}>
              {t(`${what}.yes`)}
            </Button>
            <Button ref={keep} variant="secondary" size="sm" disabled={step === 'busy'} onClick={() => setStep('closed')}>
              {t('restart.no')}
            </Button>
          </div>
        )}
      </div>
      <GroupNotice />
    </div>
  );
}

/** Shows what is inside only to a signed-in visitor (ADR-0141); a visitor without a session goes to the sign-in page. */
export function DemoGate({ children }: { children: ReactNode }) {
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
  if (state === 'ready') return children;
  return (
    <main className={styles.loading}>
      {state === 'loading' ? <LoadingMark label={t('loading')} /> : <Alert tone="danger" title={t('error')} />}
    </main>
  );
}

/** The product's own screens inside the online judge demo, with its notice. */
export function DemoArea({ brand, children }: { brand: ReactNode; children: ReactNode }) {
  return (
    <DemoGate>
      <SessionProvider initial={OWNER}>
        <AppShell brand={brand} demoNotice={<DemoNotice />}>
          {children}
        </AppShell>
      </SessionProvider>
    </DemoGate>
  );
}
