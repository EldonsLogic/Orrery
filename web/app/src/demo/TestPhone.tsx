'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { Card } from '../ui';
import { demoPhone, type PhoneCode } from './api';
import styles from './Demo.module.css';

/** The owner's code, shown to the judge (ADR-0141). `decided` changes after each decision, so a used code goes at once. */
export function TestPhone({ decided }: { decided: number }) {
  const t = useTranslations('demo.phone');
  const [now, setNow] = useState<PhoneCode | null | undefined>(undefined);
  const [step, setStep] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setInterval> | undefined;
    void demoPhone(abort.signal).then((got) => {
      if (abort.signal.aborted) return;
      setNow(got);
      const end = Date.now() + (got?.seconds ?? 5) * 1000; // by the clock: a hidden tab runs its timers late
      timer = setInterval(() => {
        const left = Math.ceil((end - Date.now()) / 1000);
        if (left > 0) return setNow((n) => (n ? { ...n, seconds: left } : n));
        clearInterval(timer);
        setStep((s) => s + 1);
      }, 1000);
    });
    return () => {
      abort.abort();
      clearInterval(timer);
    };
  }, [step, decided]);
  return (
    <Card as="section" className={styles.phone} aria-labelledby="test-phone-title">
      <h2 id="test-phone-title">{t('title')}</h2>
      {now === null ? <p role="alert">{t('error')}</p> : null}
      {now ? (
        <>
          {now.code ? (
            <p>
              <span className={styles.muted}>{t('label')}</span>
              <br />
              <bdi dir="ltr" className={styles.code} data-testid="test-phone-code">
                {now.code}
              </bdi>
            </p>
          ) : (
            <p>{t('used')}</p>
          )}
          <p className={styles.muted}>{t('next', { seconds: now.seconds })}</p>
        </>
      ) : null}
      <p className={styles.muted}>{t('body')}</p>
    </Card>
  );
}
