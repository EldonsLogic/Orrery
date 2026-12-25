'use client';

import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { AppShell } from '../components/shell/AppShell';
import { GroupNotice } from '../components/shell/GroupNotice';
import { SessionProvider } from '../components/shell/SessionProvider';
import { LoadingMark } from '../components/marks/LoadingMark';
import { Alert, Button, Icon } from '../ui';
import type { SessionState } from '../lib/session';
import { forgetVisit } from '../records/planData';
import { demoLeave, demoSession } from './api';
import { DemoNotice as NoticePoints } from './DemoNotice';
import { busyNow, watchBusy } from './patient';
import styles from './Demo.module.css';

// What the screens read to draw themselves for an owner. It grants nothing: the service decides from the cookie alone.
const OWNER: SessionState = {
  status: 'ready',
  displayName: '',
  claims: { personId: 'demo', tenantId: 'demo', roles: ['owner'], mfaSatisfied: false, sessionVersion: 1 },
  memberships: [{ tenantId: 'demo', name: '', status: 'active' }],
};

// Tells the other open tabs of this browser that the visit ended. It holds no word of the visit and is gone again at once.
const LEFT = 'seshna.demo.left';
function tellOtherTabs(): void {
  try {
    localStorage.setItem(LEFT, '1');
    localStorage.removeItem(LEFT);
  } catch { /* no storage: another tab asks for the session itself when it is looked at */ }
}

/** While the service is busy and a page asks it again by itself. Always there, so that a screen reader hears the words come. */
function BusyLine() {
  const t = useTranslations('demo');
  const waiting = useSyncExternalStore(watchBusy, busyNow, () => null);
  return (
    <div role="status" className={styles.busy}>
      {waiting ? (
        <>
          <Icon name="statusWaiting" size="sm" /> {t(waiting)}
        </>
      ) : null}
    </div>
  );
}

/**
 * The block above every demo screen: one short line that this is a demo, with what is kept, for how long and where to get
 * help under "More"; Start again and Sign out; then the line that says whose data the page shows. Both ask once more first.
 */
export function DemoNotice() {
  const t = useTranslations('demo');
  const [step, setStep] = useState<'closed' | 'ask' | 'busy' | 'error'>('closed');
  const [what, setWhat] = useState<'restart' | 'signOut'>('restart');
  const keep = useRef<HTMLButtonElement>(null), restart = useRef<HTMLButtonElement>(null), signOut = useRef<HTMLButtonElement>(null);
  const kept = useRef(false); // the question was closed with "Keep them": the focus goes back to the button that opened it
  useEffect(() => {
    if (step === 'ask') keep.current?.focus();
    if (step === 'closed' && kept.current) (what === 'restart' ? restart : signOut).current?.focus();
    kept.current = false;
  }, [step, what]);
  const ask = (next: typeof what) => {
    setWhat(next);
    setStep('ask');
  };
  const leave = async () => {
    setStep('busy');
    const left = await demoLeave(what === 'restart' ? 'restart' : 'sign-out');
    if (left === 'failed') setStep('error');
    else {
      forgetVisit();
      tellOtherTabs();
      window.location.assign(what === 'restart' && left === 'done' ? '/chat/' : '/demo/');
    }
  };
  return (
    <div className={styles.block}>
      <div className={styles.notice}>
        <details className={styles.words}>
          <summary>
            {t('short')} <span className={styles.more}><span className={styles.moreWord}>{t('more')}</span><Icon name="chevronDown" size="sm" /></span>
          </summary>
          <NoticePoints />
          <p>{t.rich('help', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}</p>
          <p>
            {t('signOut.why')}
          </p>
        </details>
        {step === 'closed' ? (
          <div className={styles.actions}>
            <Button ref={restart} variant="secondary" size="sm" onClick={() => ask('restart')}>
              {t('restart.open')}
            </Button>
            <Button ref={signOut} variant="ghost" size="sm" onClick={() => ask('signOut')}>
              {t('signOut.open')}
            </Button>
          </div>
        ) : (
          <div role="group" aria-labelledby="demo-restart" className={styles.actions}>
            <p id="demo-restart" role={step === 'error' ? 'alert' : undefined}>
              {t(step === 'error' ? 'restart.error' : `${what}.ask`)}
            </p>
            <Button variant="danger" size="sm" loading={step === 'busy'} onClick={() => void leave()}>
              {t(`${what}.yes`)}
            </Button>
            <Button ref={keep} variant="secondary" size="sm" disabled={step === 'busy'} onClick={() => {
              kept.current = true;
              setStep('closed');
            }}>
              {t('restart.no')}
            </Button>
          </div>
        )}
      </div>
      <BusyLine />
      <GroupNotice />
    </div>
  );
}

/**
 * Shows what is inside only to a signed-in visitor (ADR-0141); a visitor without a session goes to the sign-in page. On a shared
 * computer a page that was drawn before must not come back for the next person: with the Back button, in another tab that is
 * still open, or in one that is looked at again after the session ended.
 */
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
    const afresh = () => {
      setState('loading'); // what was drawn is gone before the page is read again
      window.location.reload();
    };
    const back = (e: PageTransitionEvent) => {
      if (e.persisted) afresh();
    };
    const left = (e: StorageEvent) => {
      if (e.key !== LEFT || !e.newValue) return;
      forgetVisit(); // each tab keeps its own records
      afresh();
    };
    const looked = () => {
      if (document.visibilityState !== 'visible') return;
      void demoSession(abort.signal).then((s) => {
        if (abort.signal.aborted || !s || s.signedIn) return;
        forgetVisit();
        setState('loading');
        window.location.replace('/demo/');
      });
    };
    window.addEventListener('pageshow', back);
    window.addEventListener('storage', left);
    document.addEventListener('visibilitychange', looked);
    return () => {
      abort.abort();
      window.removeEventListener('pageshow', back);
      window.removeEventListener('storage', left);
      document.removeEventListener('visibilitychange', looked);
    };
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
