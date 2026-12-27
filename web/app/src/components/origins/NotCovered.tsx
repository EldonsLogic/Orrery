'use client';

import { useLocale, useTranslations } from 'next-intl';
import { Alert } from '../../ui';
import { joinList, pick } from '../../blueprint/format';
import type { NotCovered as Data } from '../../blueprint/notCovered';
import styles from './PlanOrigins.module.css';

/** What the plan does not cover for the owner's kind of business, each part with its request (WEB-062). */
export function NotCovered({ data }: { data: Data | null | 'bad' }) {
  const t = useTranslations('notCovered');
  const locale = useLocale();
  if (data === null) return null;
  if (data === 'bad') return <Alert tone="warning" title={t('title')}>{t('unavailable')}</Alert>;
  const quoted = { q: (c: React.ReactNode) => <bdi>{c}</bdi> };
  return (
    <section aria-labelledby="not-covered-h" className={styles.root}>
      <h2 id="not-covered-h" className={styles.title}>{t('title')}</h2>
      {data.kind === 'unknown' ? <p className={styles.muted}>{t('unknown')}</p> : null}
      {data.kind === 'person' ? (
        <p className={styles.muted}>{data.words ? t.rich('person', { ...quoted, words: data.words }) : t('personNoWords')}</p>
      ) : null}
      {data.kind === 'listed' ? (
        <>
          <p className={styles.muted}>{t('intro')} {pick(data.note, locale, '')}</p>
          <ul role="list" className={styles.rows}>
            {data.needs.map((n) => (
              <li key={n.ref} className={styles.row}>
                <span className={styles.value}>{pick(n.label, locale, '')}</span>
                <span className={styles.muted}>{t.rich('requested', { ...quoted, brand: (c) => <bdi>{c}</bdi>, id: n.request.slice(0, 11) })}</span>
              </li>
            ))}
          </ul>
          {data.mayNotNeed.length > 0 ? (
            <p className={styles.muted}>{t('mayNotNeed', { parts: joinList(data.mayNotNeed.map((x) => pick(x, locale, '')), locale) })}</p>
          ) : null}
        </>
      ) : null}
      <p className={styles.muted}>{t('notPriced')}</p>
    </section>
  );
}
