'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button } from '../../ui';
import { LoadingMark } from '../marks/LoadingMark';
import type { PracticeAnswer } from './port';
import { inLocale } from './words';
import styles from './Practice.module.css';

/** What a page of the practice company shows in its place: that it is loading, or why it is not there and what to do. */
export function PracticeStates({ answer, retry }: { answer: Exclude<PracticeAnswer, { kind: 'ready' }> | null; retry: () => void }) {
  const t = useTranslations('practice');
  const locale = useLocale();
  if (!answer || answer.kind === 'signedOut') {
    return (
      <>
        <span hidden data-page-state={answer ? 'signed-out' : 'loading'} />
        <LoadingMark label={t('loading')} />
      </>
    );
  }
  if (answer.kind === 'notApproved') {
    return (
      <Alert tone="info" title={t('notApproved.text')}>
        <span hidden data-page-state="error" />
        <Link href="/approval/" className={styles.link}>
          {t('notApproved.link')}
        </Link>
      </Alert>
    );
  }
  const again = (
    <Button variant="secondary" size="sm" className={styles.retry} onClick={retry}>
      {t('error.retry')}
    </Button>
  );
  if (answer.kind === 'refused') {
    return (
      <Alert tone="warning" title={t(answer.again ? 'error.title' : 'refused.title')}>
        <span hidden data-page-state="error" />
        <p>{inLocale(answer.message, locale)}</p>
        {answer.again ? again : (
          <Link href="/chat/" className={styles.link}>
            {t('refused.link')}
          </Link>
        )}
      </Alert>
    );
  }
  return (
    <Alert tone="danger" title={t('error.title')}>
      <span hidden data-page-state="error" />
      <p>{t('error.text')}</p>
      {again}
    </Alert>
  );
}
