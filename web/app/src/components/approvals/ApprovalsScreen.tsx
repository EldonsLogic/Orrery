'use client';

import Link from 'next/link';
import { useTranslations } from 'next-intl';
import { CompanyLine } from '../practice/CompanyLine';
import { PracticeStates } from '../practice/PracticeStates';
import { WaitingSection } from '../practice/WaitingSection';
import { usePractice } from '../practice/usePractice';
import styles from '../practice/Practice.module.css';

/** The approvals of the online judge demo (WEB-062): what waits in the judge's practice company, and their decision on it. */
export function ApprovalsScreen() {
  const t = useTranslations('approvals');
  const { answer, retry, desk } = usePractice();
  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      {answer?.kind === 'ready' ? (
        <>
          <CompanyLine company={answer.data.notices.company} />
          <WaitingSection held={answer.data.held} approved={answer.data.approved.length} vat={answer.data.vatRegistered} desk={desk} />
          <p>{t.rich('reminders', { link: (c) => <Link href="/reminders/" className={styles.inlineLink}>{c}</Link> })}</p>
        </>
      ) : (
        <PracticeStates answer={answer} retry={retry} />
      )}
    </div>
  );
}
