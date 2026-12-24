'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Icon } from '../../ui';
import button from '../../ui/Button.module.css';
import { cx } from '../../ui/cx';
import { amountText } from './words';
import styles from './Practice.module.css';

type Amount = { amount: string | number; currency: string };

/**
 * Above the figures of the practice company (Home, Reports, Departments): what still waits for a person, so that a figure of
 * zero reads as "not decided yet", and the way to the decision. When nothing waits, one quiet line.
 */
export function WaitingCall({ count, sales, vat = false }: { count: number; sales?: Amount; vat?: boolean }) {
  const t = useTranslations('practiceHome');
  const currency = useTranslations('home.currency');
  const locale = useLocale();
  if (count === 0) {
    return (
      <Alert tone="info" title={t('line')}>
        {t('waiting', { count })}
      </Alert>
    );
  }
  return (
    <section className={styles.call} aria-labelledby="waiting-call">
      <Icon name="statusWaiting" size="md" className={styles.warn} />
      <div className={styles.callText}>
        <h2 id="waiting-call" className={styles.subheading}>
          {t('call.title', { count })}
        </h2>
        <p>
          {sales ? <>{t.rich(vat ? 'call.salesNet' : 'call.sales', { amount: () => <span className={styles.strong}><bdi>{amountText(String(sales.amount), locale)}</bdi> {currency.has(sales.currency) ? currency(sales.currency) : sales.currency}</span> })} </> : null}
          {t('call.why')}
        </p>
        <p className={styles.quiet}>{t('line')}</p>
      </div>
      <Link href="/approvals/" className={cx(button.root, button.primary, button.md, styles.callGo)}>
        {t('call.go')}
      </Link>
    </section>
  );
}
