'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button } from '../../ui';
import { LoadingMark } from '../marks/LoadingMark';
import { BuildSection } from './BuildSection';
import { MonthSection } from './MonthSection';
import { WaitingSection } from './WaitingSection';
import { readPractice, type PracticeAnswer } from './port';
import { inLocale } from './words';
import styles from './Practice.module.css';

/**
 * "Your practice company" of the online judge demo (WEB-062): the approved plan built on a stand-in, one made-up month
 * and what waits for a person. Read only. Whose records these are is said above the page (GroupNotice) in every state.
 */
export function PracticeScreen() {
  const t = useTranslations('practice');
  const shared = useTranslations('shell.group.notice');
  const locale = useLocale();
  const [answer, setAnswer] = useState<PracticeAnswer | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    setAnswer(null);
    void readPractice(abort.signal).then((a) => {
      if (abort.signal.aborted) return;
      if (a.kind === 'signedOut') window.location.replace('/demo/');
      else setAnswer(a);
    });
    return () => abort.abort();
  }, [attempt]);

  const state = (): ReactNode => {
    if (!answer || answer.kind === 'signedOut') return <LoadingMark label={t('loading')} />;
    if (answer.kind === 'notApproved') {
      return (
        <Alert tone="info" title={t('notApproved.text')}>
          <Link href="/approval/" className={styles.link}>
            {t('notApproved.link')}
          </Link>
        </Alert>
      );
    }
    if (answer.kind === 'refused') {
      return (
        <Alert tone="warning" title={t('refused.title')}>
          <p>{inLocale(answer.message, locale)}</p>
          <Link href="/chat/" className={styles.link}>
            {t('refused.link')}
          </Link>
        </Alert>
      );
    }
    if (answer.kind === 'error') {
      return (
        <Alert tone="danger" title={t('error.title')}>
          <p>{t('error.text')}</p>
          <Button variant="secondary" size="sm" className={styles.retry} onClick={() => setAttempt((n) => n + 1)}>
            {t('error.retry')}
          </Button>
        </Alert>
      );
    }
    const { data } = answer;
    const company = inLocale(data.notices.company, locale);
    return (
      <>
        {/* The line above the page says it already; it is repeated only if the service ever words it differently. */}
        {company === shared('practice') ? null : <p className={styles.note}>{company}</p>}
        <BuildSection data={data} />
        <MonthSection month={data.month} notice={data.notices.month} held={data.held.length} />
        <WaitingSection held={data.held} />
      </>
    );
  };

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      {state()}
    </div>
  );
}
