'use client';

import { useLocale, useTranslations } from 'next-intl';
import { dayText } from '../../reports/format';
import type { Held } from './port';
import { amountText, inLocale } from './words';
import styles from './Practice.module.css';

/** What waits for a person, as a list. Orders the plan's own approval rules stopped come first. No decision is taken here. */
export function WaitingSection({ held }: { held: ReadonlyArray<Held> }) {
  const t = useTranslations('practice.waiting');
  const locale = useLocale();
  const groups = [
    { id: 'rules', items: held.filter((h) => h.approvers.length > 0) },
    { id: 'postings', items: held.filter((h) => h.approvers.length === 0) },
  ] as const;
  const who = (h: Held) =>
    h.approvers.length === 0 ? t('anyone') : h.approvers.map((a) => inLocale(a, locale)).join(t('then'));
  return (
    <section className={styles.section} aria-labelledby="practice-waiting">
      <div className={styles.sectionHead}>
        <h2 id="practice-waiting" className={styles.heading}>
          {t('title')}
        </h2>
      </div>
      <p className={styles.quiet}>{held.length > 0 ? t('intro', { count: held.length }) : t('empty')}</p>
      {groups.map((g) =>
        g.items.length === 0 ? null : (
          <div key={g.id} className={styles.stack}>
            <h3 className={styles.subheading}>{t(g.id)}</h3>
            <ul className={styles.cards} data-group={g.id}>
              {g.items.map((h) => (
                <li key={h.id} className={styles.card}>
                  <div className={styles.cardTop}>
                    <p className={styles.kind}>
                      {inLocale(h.label, locale)} <bdi dir="ltr" className={styles.quiet}>{h.id}</bdi>
                    </p>
                    <p className={styles.sum}>
                      <bdi dir="ltr">
                        <span className={styles.currency}>{h.currency}</span> {amountText(h.amount, locale)}
                      </bdi>
                    </p>
                  </div>
                  <p>
                    <bdi>{inLocale(h.partyName, locale)}</bdi>
                  </p>
                  <p className={styles.quiet}>{dayText(h.date, locale)}</p>
                  <dl className={styles.facts}>
                    <div>
                      <dt>{t('reason')}</dt>
                      <dd>{inLocale(h.reason, locale)}</dd>
                    </div>
                    <div>
                      <dt>{t('approver')}</dt>
                      <dd>{who(h)}</dd>
                    </div>
                  </dl>
                </li>
              ))}
            </ul>
          </div>
        ),
      )}
    </section>
  );
}
