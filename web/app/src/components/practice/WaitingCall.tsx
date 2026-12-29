'use client';

import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Icon } from '../../ui';
import button from '../../ui/Button.module.css';
import { cx } from '../../ui/cx';
import { amountText } from './words';
import styles from './Practice.module.css';

type Amount = { amount: string | number; currency: string };

/**
 * Above the figures of the practice company (Home, Reports, Departments): what still waits for a person, so that a figure of
 * zero reads as "not decided yet", and the way to the decision.
 */
export function WaitingCall({ count, sales, vat = false }: { count: number; sales?: Amount; vat?: boolean }) {
  const t = useTranslations('practiceHome');
  const currency = useTranslations('home.currency');
  const locale = useLocale();
  const amount = ({ amount: figure, currency: code }: Amount) => {
    const unit = currency.has(code) ? currency(code) : code;
    const shown = <bdi>{amountText(String(figure), locale)}</bdi>;
    return <span className={styles.strong}>{locale === 'ar' ? <>{shown} {unit}</> : <>{unit} {shown}</>}</span>;
  };
  return (
    <section className={styles.call} aria-labelledby="waiting-call">
      <Icon name="statusWaiting" size="md" className={styles.warn} />
      <div className={styles.callText}>
        <h2 id="waiting-call" className={styles.subheading}>
          {t('call.title', { count })}
        </h2>
        <p>
          {sales ? <>{t.rich(vat ? 'call.salesNet' : 'call.sales', { amount: () => amount(sales) })} </> : null}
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
