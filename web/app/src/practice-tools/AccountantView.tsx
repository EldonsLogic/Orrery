'use client';

import { useLocale, useTranslations } from 'next-intl';
import { inLocale } from '../components/practice/words';
import practice from '../components/practice/Practice.module.css';
import { Icon } from '../ui';
import { PlanPage } from './PlanPage';
import { readAccountant, type Rule } from './port';
import styles from './PlanTools.module.css';

function RuleRow({ rule }: { rule: Rule }) {
  const t = useTranslations('demoAccountant');
  const locale = useLocale();
  const when = rule.when.map((w) => inLocale(w, locale));
  return (
    <details className={styles.fold}>
      <summary>
        <Icon name="chevronDown" className={styles.sign} />
        <span className={practice.stepName}>{inLocale(rule.label, locale)}</span>
        <span className={practice.quiet}>{when.length ? when.join(locale === 'ar' ? '، ' : ', ') : t('always')}</span>
      </summary>
      <div className={styles.inside}>
        <dl className={practice.facts}>
          <dt>{t('applies')}</dt>
          <dd>{inLocale(rule.applies, locale)}</dd>
          <dt>{t('steps')}</dt>
          {rule.steps.map((s, i) => (
            <dd key={i}>
              {inLocale(s.role, locale)} ({inLocale(s.mode, locale)}){s.then ? `. ${t('later', { hours: s.hours!, role: inLocale(s.then, locale) })}` : null}
            </dd>
          ))}
        </dl>
      </div>
    </details>
  );
}

/** What the approved plan sets for the books, in the parts an accountant would read. Read only: nobody has signed or checked it. */
export function AccountantView() {
  const t = useTranslations('demoAccountant');
  const locale = useLocale();
  return (
    <PlanPage title={t('title')} read={readAccountant}>
      {(data) => (
        <>
          <p className={practice.intro}>{t('intro', { company: inLocale(data.company, locale) })}</p>
          <p className={practice.note}>{t('signs')}</p>
          {data.sections.map((s) => (
            <section key={s.title.en} className={practice.section}>
              <h2 className={practice.heading}>{inLocale(s.title, locale)}</h2>
              {s.text ? <p>{inLocale(s.text, locale)}</p> : null}
              {s.rules.length ? (
                <ul className={styles.groups}>
                  {s.rules.map((r) => (
                    <li key={r.label.en}>
                      <RuleRow rule={r} />
                    </li>
                  ))}
                </ul>
              ) : null}
              {s.rows.length ? (
                <dl className={styles.rows}>
                  {s.rows.map((r) => (
                    <div key={r.label.en}>
                      <dt>{inLocale(r.label, locale)}</dt>
                      <dd>
                        <bdi>{inLocale(r.value, locale)}</bdi>
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : null}
            </section>
          ))}
        </>
      )}
    </PlanPage>
  );
}
