'use client';

import { useLocale, useTranslations } from 'next-intl';
import { Icon, type IconName } from '../../ui';
import { dayText } from '../../reports/format';
import type { Practice, Row, Text } from './port';
import { OwedSum } from './OwedSum';
import { amountText, inLocale } from './words';
import styles from './Practice.module.css';

type Look = { icon: IconName; tone: string };
const good: Look = { icon: 'statusDone', tone: 'good' };
const waiting: Look = { icon: 'statusWaiting', tone: 'warn' };
const bad: Look = { icon: 'statusStopped', tone: 'bad' };
// The icon and colour only repeat the words beside them; a status this page does not know gets the warning sign.
const STATUS: Readonly<Record<string, Look>> = {
  match: good,
  within_tolerance: good,
  blocked_by_approval: waiting,
  mismatch: bad,
  invalid_actual: bad,
  not_compared: { icon: 'statusOpen', tone: 'quiet' },
};
const unknown: Look = { icon: 'warning', tone: 'warn' };

function Status({ status, label }: { status: string; label: string }) {
  const look = Object.hasOwn(STATUS, status) ? STATUS[status]! : unknown;
  return (
    <span className={styles.status} data-status={status}>
      <Icon name={look.icon} className={styles[look.tone]} />
      {label}
    </span>
  );
}

/** The made-up month: each figure we expected beside what the practice copy showed, and what was not tested. */
export function MonthSection({ month, notice, held, drafts, vat }: { month: Practice['month']; notice: Text; held: number; /** An invoice or a bill still waits. */ drafts: boolean; vat: boolean }) {
  const t = useTranslations('practice.month');
  const locale = useLocale();
  // The words are the answer's own. No green tick while something still waits for a person.
  const verdict = month.verdict === 'pass' && held === 0 ? good : month.verdict === 'pass' || month.verdict === 'pass_with_warnings' ? waiting : bad;
  // A company that is not registered has no VAT, which one line says better than rows of zero. A figure that is not zero stays.
  const noVat = (r: Row) => !vat && r.metric.startsWith('vat_') && [r.expected, r.actual].every((x) => x !== null && !/[1-9]/.test(x));
  const rows = month.rows.filter((r) => !noVat(r));
  // A phone turns each row into a card (CSS), which drops the table's roles in some browsers, so they are written out.
  const amount = (row: Row, value: string | null, header: string) => (
    <td role="cell" className={styles.amount}>
      <span className={styles.cellLabel} aria-hidden="true">
        {header}
      </span>
      {value === null ? (
        <span className={styles.quiet}>{t('notYet')}</span>
      ) : (
        <bdi dir="ltr">
          <span className={styles.currency}>{row.currency}</span> {amountText(value, locale)}
        </bdi>
      )}
    </td>
  );
  return (
    <section className={styles.section} aria-labelledby="practice-month">
      <div className={styles.sectionHead}>
        <h2 id="practice-month" className={styles.heading}>
          {t('title')}
        </h2>
        <p className={styles.done}>
          <Icon name="statusDone" className={styles.good} />
          {t('done')}
        </p>
      </div>
      <p className={styles.note}>{inLocale(notice, locale)}</p>
      <div className={styles.verdict} data-verdict={month.verdict}>
        <Icon name={verdict.icon} size="md" className={styles[verdict.tone]} />
        <div>
          <p className={styles.verdictText}>{inLocale(month.verdictLabel, locale)}</p>
          <p className={styles.quiet}>
            {t('period', { from: dayText(month.period[0], locale), to: dayText(month.period[1], locale) })}
          </p>
          <p className={styles.quiet}>
            {t('documents', { count: month.documents })} · {t('orders', { count: month.orders })}
          </p>
        </div>
      </div>
      <table role="table" className={styles.table}>
        <caption className={styles.caption}>{t('caption')}</caption>
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader" scope="col">{t('figure')}</th>
            <th role="columnheader" scope="col" className={styles.amount}>{t('expected')}</th>
            <th role="columnheader" scope="col" className={styles.amount}>{t('actual')}</th>
            <th role="columnheader" scope="col">{t('status')}</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {rows.map((row) => (
            <tr role="row" key={`${row.metric}-${row.currency}`}>
              <th role="rowheader" scope="row">{inLocale(row.label, locale)}</th>
              {amount(row, row.expected, t('expected'))}
              {amount(row, row.actual, t('actual'))}
              <td role="cell">
                <Status status={row.status} label={inLocale(row.statusLabel, locale)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length < month.rows.length ? <p className={styles.quiet}>{t('noVat')}</p> : null}
      {month.owed ? <OwedSum owed={month.owed} className={styles.quiet} amount={(v) => <bdi dir="ltr">{amountText(v, locale)}</bdi>} /> : null}
      {drafts ? <p className={styles.quiet}>{t('drafts', { vat: vat ? 'yes' : 'no' })}</p> : null}
      {month.warnings.length > 0 ? (
        <div className={styles.aside}>
          <h3 className={styles.subheading}>{t('warnings')}</h3>
          <ul className={styles.plain}>
            {month.warnings.map((w, i) => (
              <li key={i}>{inLocale(w.label, locale)}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {month.notTested.length > 0 ? (
        <div className={styles.aside}>
          <h3 className={styles.subheading}>{t('notTested')}</h3>
          <ul className={styles.plain}>
            {month.notTested.map((item) => (
              <li key={item.en}>{inLocale(item, locale)}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
