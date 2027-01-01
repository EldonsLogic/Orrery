'use client';

import { Fragment, type ReactNode } from 'react';
import { usePathname } from 'next/navigation';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { accessGivers, closedToAll, mayOpen, waitsForLimit } from '../../access/pages';
import { identityOf } from '../../lib/liveData';
import { Alert, Button } from '../../ui';
import { LoadingMark } from '../marks/LoadingMark';
import { useSession } from './SessionProvider';
import styles from './Access.module.css';

/** The plan was not read, or not in full: only the start page is open, and the person can ask for it again. */
export function PlanFailed() {
  const t = useTranslations('shell.access.failed');
  const { retryPlan } = useSession();
  const again = () => {
    retryPlan();
    document.getElementById('main')?.focus(); // this button goes away with the question; the page area stays
  };
  return (
    <Alert tone="danger" title={t('title')}>
      <div className={styles.words}>
        <p>{t('body')}</p>
        <Button onClick={again}>{t('retry')}</Button>
      </div>
    </Alert>
  );
}

/** Who can give access, by the names of the roles in the company's plan. For a role that waits for its limit nobody can. */
export function WhoGivesAccess() {
  const t = useTranslations('shell.access');
  const locale = useLocale();
  const { session, access } = useSession();
  if (session.status !== 'ready') return null;
  if (waitsForLimit(access.plan, session.claims.roles)) return <p>{t('place')}</p>;
  const names = accessGivers(access.plan, locale);
  if (names.length === 0) return <p>{t('askOwner')}</p>;
  // Each name is the company's own text: isolated, so that its direction cannot turn the sentence around.
  return <p>{t('ask', { count: names.length, roles: new Intl.ListFormat(locale, { type: 'disjunction' }).format(names.map((n) => `\u2068${n}\u2069`)) })}</p>;
}

/**
 * The guard on every address of the signed-in area (WEB-011). A page that the table (access/pages.ts) does not open for this
 * person is never rendered. Whoever cannot give access gets the same answer whether a module is off, the role is not in its list or
 * the address is unknown, so it tells nothing about the company; `closedToAll` says who is told that no role opens the page. It is a courtesy: the server's own check on each request is the control.
 * A page starts anew for another company, person, role set or session: nothing it holds (a chat, a file read for an import, a
 * half-filled form) goes along.
 */
export function PageGate({ children }: { children: ReactNode }) {
  const t = useTranslations('shell.access');
  const pathname = usePathname() ?? '';
  const { session, access } = useSession();
  if (session.status !== 'ready') return null;
  if (mayOpen(access.plan, session.claims.roles, pathname)) return <Fragment key={identityOf(session.claims)}>{children}</Fragment>;
  if (access.status === 'loading') return <><span hidden data-page-state="loading" /><LoadingMark label={t('loading')} /></>;
  return (
    <section aria-labelledby="access-title" className={styles.closed}>
      <span hidden data-page-state="error" />
      <h1 id="access-title" className={styles.heading}>{t('title')}</h1>
      {access.status === 'failed' ? <PlanFailed /> : access.status === 'none' ? <p>{t(access.plan ? 'noPlan.later' : 'noPlan.wait')}</p> : closedToAll(access.plan, session.claims.roles, pathname) ? <p>{t('noRole')}</p> : <><p>{t('body')}</p><WhoGivesAccess /></>}
      <p><Link href="/home/" className={styles.link}>{t('home')}</Link></p>
    </section>
  );
}
