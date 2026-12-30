'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { Alert, Button } from '../ui';
import type { LiveServices } from '../lib/live';
import { fetchReview, type LiveReview } from './live';
import { TryPlan } from './TryPlan';
import styles from '../components/approval/Approval.module.css';

/** "Try your plan" at its own address (WEB-062). It answers only for the plan the owner approved; before that it says what
 * to do first and leads there. */
export function TryPlanPage({ services }: { services: LiveServices }) {
  const t = useTranslations('ownerApproval');
  const tb = useTranslations('blueprint.live');
  const td = useTranslations('demo');
  const [state, setState] = useState<LiveReview>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const { url, token, online } = services;
  useEffect(() => {
    const abort = new AbortController();
    setState({ status: 'loading' });
    void fetchReview({ url, token, online }, abort.signal).then((s) => {
      if (!abort.signal.aborted) setState(s);
    });
    return () => abort.abort();
  }, [url, token, online, attempt]);

  const titled = (notice: ReactNode) => (
    <div className={styles.route}>
      <h1 className={styles.title}>{t('try.title')}</h1>
      {notice}
      <p className={styles.muted}>{t('try.example')}</p>
    </div>
  );
  if (state.status === 'review') {
    return state.view.state?.value === 'approved'
      ? <div className={styles.route}><TryPlan services={services} page /></div>
      : titled(<Alert tone="info"><span hidden data-page-state="error" />{t('try.first')} <Link href="/approval/">{td('chat.next.approval')}</Link></Alert>);
  }
  if (state.status === 'loading') return titled(<Alert tone="info"><span hidden data-page-state="loading" />{tb('loading')}</Alert>);
  if (state.status === 'incomplete') return titled(<Alert tone="info"><span hidden data-page-state="error" />{tb('incomplete')} <Link href="/chat/">{tb('toChat')}</Link></Alert>);
  return titled(
    <Alert tone="danger">
      <span hidden data-page-state="error" />
      {online ? td('error') : state.status === 'expired' ? t('live.expired') : tb('error')}
      {online ? <div className={styles.retry}><Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>{td('retry')}</Button></div> : null}
    </Alert>,
  );
}
