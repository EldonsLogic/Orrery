'use client';

import { useLocale, useTranslations } from 'next-intl';
import { BuildSection } from './BuildSection';
import { MonthSection } from './MonthSection';
import { PracticeStates } from './PracticeStates';
import { WaitingSection } from './WaitingSection';
import { usePractice } from './usePractice';
import { inLocale } from './words';
import styles from './Practice.module.css';

/**
 * "Your practice company" of the online judge demo (WEB-062): the approved plan built on a stand-in, one made-up month
 * and what waits for a person, who can decide here. Whose records these are is said above the page (GroupNotice).
 */
export function PracticeScreen() {
  const t = useTranslations('practice');
  const shared = useTranslations('shell.group.notice');
  const locale = useLocale();
  const { answer, retry, desk } = usePractice();
  const data = answer?.kind === 'ready' ? answer.data : null;
  const company = data && inLocale(data.notices.company, locale);

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t('title')}</h1>
        <p className={styles.intro}>{t('intro')}</p>
      </header>
      {data ? (
        <>
          {/* The line above the page says it already; it is repeated only if the service ever words it differently. */}
          {company === shared('practice') ? null : <p className={styles.note}>{company}</p>}
          <BuildSection data={data} />
          <MonthSection month={data.month} notice={data.notices.month} held={data.held.length} vat={data.vatRegistered} />
          <WaitingSection held={data.held} approved={data.approved.length} vat={data.vatRegistered} desk={desk} />
        </>
      ) : (
        <PracticeStates answer={answer?.kind === 'ready' ? null : answer} retry={retry} />
      )}
    </div>
  );
}
