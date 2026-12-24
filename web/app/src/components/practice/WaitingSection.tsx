'use client';

import { useLocale, useTranslations } from 'next-intl';
import { VisuallyHidden } from '../../ui';
import { dayText } from '../../reports/format';
import type { Held, Text } from './port';
import { amountText, inLocale } from './words';
import styles from './Practice.module.css';

const same = (a: Text, b: Text) => a.en === b.en && a.ar === b.ar;

/**
 * What waits for a person. Orders the plan's own approval rules stopped come first, as cards; the rest is one compact
 * table, with the reason said once above it when it is the same for all. No decision is taken here.
 */
export function WaitingSection({ held }: { held: ReadonlyArray<Held> }) {
  const t = useTranslations('practice.waiting');
  const locale = useLocale();
  const rules = held.filter((h) => h.approvers.length > 0);
  const kept = held.filter((h) => h.approvers.length === 0);
  const shared = kept.every((h) => same(h.reason, kept[0]!.reason));
  const who = (h: Held) => (h.approvers.length === 0 ? t('anyone') : h.approvers.map((a) => inLocale(a, locale)).join(t('then')));
  const facts = (h: Held) => (
    <>
      <div>
        <dt>{t('reason')}</dt>
        <dd>{inLocale(h.reason, locale)}</dd>
      </div>
      <div>
        <dt>{t('approver')}</dt>
        <dd>{who(h)}</dd>
      </div>
    </>
  );
  const sum = (h: Held) => (
    <bdi dir="ltr">
      <span className={styles.currency}>{h.currency}</span> {amountText(h.amount, locale)}
    </bdi>
  );
  return (
    <section className={styles.section} aria-labelledby="practice-waiting">
      <div className={styles.sectionHead}>
        <h2 id="practice-waiting" className={styles.heading}>
          {t('title')}
        </h2>
      </div>
      <p className={styles.quiet}>{held.length > 0 ? t('intro', { count: held.length }) : t('empty')}</p>
      {rules.length === 0 ? null : (
        <div className={styles.stack}>
          <h3 className={styles.subheading}>{t('rules')}</h3>
          <ul className={styles.cards} data-group="rules">
            {rules.map((h) => (
              <li key={h.id} className={styles.card}>
                <div className={styles.cardTop}>
                  <p className={styles.kind}>
                    {inLocale(h.label, locale)} <bdi dir="ltr" className={styles.quiet}>{h.id}</bdi>
                  </p>
                  <p className={styles.sum}>{sum(h)}</p>
                </div>
                <p>
                  <bdi>{inLocale(h.partyName, locale)}</bdi>
                </p>
                <p className={styles.quiet}>{dayText(h.date, locale)}</p>
                <dl className={styles.facts}>{facts(h)}</dl>
              </li>
            ))}
          </ul>
        </div>
      )}
      {kept.length === 0 ? null : (
        <div className={styles.stack}>
          <h3 className={styles.subheading}>{t('postings')}</h3>
          {shared ? (
            <dl className={styles.shared} data-shared="true">
              {facts(kept[0]!)}
            </dl>
          ) : null}
          {/* Roles written out, as in the month's table: a phone lays each row out as two short lines (CSS). */}
          <table role="table" className={`${styles.table} ${styles.entries}`} data-group="postings">
            <caption>
              <VisuallyHidden>{t('postings')}</VisuallyHidden>
            </caption>
            <thead role="rowgroup">
              <tr role="row">
                <th role="columnheader" scope="col">{t('document')}</th>
                <th role="columnheader" scope="col">{t('party')}</th>
                <th role="columnheader" scope="col">{t('date')}</th>
                <th role="columnheader" scope="col" className={styles.amount}>{t('amount')}</th>
                {shared ? null : <th role="columnheader" scope="col">{t('reason')}</th>}
              </tr>
            </thead>
            <tbody role="rowgroup">
              {kept.map((h) => (
                <tr role="row" key={h.id}>
                  <th role="rowheader" scope="row">
                    {inLocale(h.label, locale)} <bdi dir="ltr" className={`${styles.quiet} ${styles.ref}`}>{h.id}</bdi>
                  </th>
                  <td role="cell" className={styles.party}>
                    <bdi>{inLocale(h.partyName, locale)}</bdi>
                  </td>
                  <td role="cell" className={styles.date}>{dayText(h.date, locale)}</td>
                  <td role="cell" className={styles.amount}>{sum(h)}</td>
                  {shared ? null : (
                    <td role="cell" className={styles.why}>
                      {inLocale(h.reason, locale)} <span className={styles.quiet}>{t('approver')}: {who(h)}</span>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
