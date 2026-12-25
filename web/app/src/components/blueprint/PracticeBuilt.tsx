'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { Icon } from '../../ui';
import { readPractice } from '../practice/port';
import styles from './Blueprint.module.css';

/** WEB-062, under the bar of the real company: how far the practice company of the demo is, as its own page says it. */
export function PracticeBuilt({ approved }: { approved: boolean }) {
  const t = useTranslations('blueprint.bar');
  const [built, setBuilt] = useState(false);
  useEffect(() => {
    setBuilt(false);
    if (!approved) return;
    const abort = new AbortController();
    void readPractice(abort.signal).then((a) => {
      if (abort.signal.aborted || a.kind !== 'ready') return;
      const { build, month } = a.data;
      setBuilt(build.checks.passed === build.checks.total && month.verdict.startsWith('pass'));
    });
    return () => abort.abort();
  }, [approved]);
  if (!approved) return <p className={styles.barOf}><Icon name="statusOpen" /> {t('practiceLater')}</p>;
  if (!built) return null; // the practice company says so itself, or nothing is said of it
  return (
    <p className={styles.barOf}>
      <Icon name="statusDone" /> {t('practice')} <Link href="/practice/">{t('open')}</Link>
    </p>
  );
}
