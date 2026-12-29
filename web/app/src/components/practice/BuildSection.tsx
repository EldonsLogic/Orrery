'use client';

import { useRef } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Button, Icon } from '../../ui';
import { useReveal } from './reveal';
import type { Practice } from './port';
import { inLocale } from './words';
import styles from './Practice.module.css';

/** How the plan was turned into the practice copy: the steps with their counts, the checks, the actions, what was left out. */
export function BuildSection({ data }: { data: Practice }) {
  const t = useTranslations('practice.build');
  const locale = useLocale();
  const { build, notices } = data;
  const { shown, running, finish } = useReveal(build.steps.length, data.planDigest);
  const heading = useRef<HTMLHeadingElement>(null);
  const passed = build.checks.total > 0 && build.checks.passed === build.checks.total;
  return (
    <section className={styles.section} aria-labelledby="practice-build">
      <div className={styles.sectionHead}>
        <h2 id="practice-build" ref={heading} tabIndex={-1} className={styles.heading}>
          {t('title')}
        </h2>
        <p className={styles.done}>
          <Icon name="statusDone" className={styles.good} />
          {t('done')}
        </p>
        {running ? (
          <Button
            variant="ghost"
            size="sm"
            className={styles.skip}
            onClick={() => {
              finish();
              heading.current?.focus({ preventScroll: true });
            }}
          >
            {t('skip')}
          </Button>
        ) : null}
      </div>
      <div className={styles.split}>
        <div className={styles.beside}>
          {/* The checks ran inside the practice copy, so their count stands in the box that says where that was. */}
          <div className={styles.note}>
            <p>{inLocale(notices.build, locale)}</p>
            <p className={styles.result} data-waiting={running ? 'true' : undefined}>
              <Icon name={passed ? 'statusDone' : 'warning'} size="md" className={passed ? styles.good : styles.warn} />
              {t('checks', { passed: build.checks.passed, total: build.checks.total })}
            </p>
          </div>
          <p className={styles.note}>{inLocale(notices.teamCheck, locale)}</p>
        </div>
        <div className={styles.stack}>
          <ol className={styles.steps} aria-label={t('stepsLabel')}>
            {build.steps.map((step, i) => {
              const row = (
                <>
                  <span className={styles.number} aria-hidden="true">
                    {i + 1}
                  </span>
                  <span className={styles.stepName}>{inLocale(step.label, locale)}</span>
                  <span className={styles.stepCount}>{step.count}</span>
                </>
              );
              // a list of parts opens only when the answer says which of them are samples
              const names = step.kind === 'component.enable' && !step.samples ? undefined : step.names;
              return (
                <li key={step.kind} className={styles.step} data-waiting={i >= shown ? 'true' : undefined}>
                  {names ? (
                    <details>
                      <summary>
                        {row}
                        <Icon name="chevronDown" className={styles.sign} />
                      </summary>
                      <ul className={styles.plain}>
                        {names.en.map((en, n) => (
                          <li key={n}>
                            <bdi>{inLocale({ en, ar: names.ar[n]! }, locale)}</bdi>
                            {step.samples?.includes(n) ? ` ${t('sample')}` : null}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : (
                    row
                  )}
                </li>
              );
            })}
          </ol>
          <dl className={styles.totals} data-waiting={running ? 'true' : undefined}>
            <div className={styles.total}>
              <dt>{t('total')}</dt>
              <dd className={styles.figure}>{build.stepCount}</dd>
            </div>
            <div className={styles.total}>
              <dt>{t('tools')}</dt>
              <dd className={styles.figure}>{build.tools.total}</dd>
              <dd className={styles.sub}>{t('readOnly', { count: build.tools.readOnly })}</dd>
              <dd className={styles.sub}>{t('needPerson', { count: build.tools.needPerson })}</dd>
            </div>
          </dl>
        </div>
      </div>
      {build.leftOut.length > 0 ? (
        <div className={styles.aside}>
          <h3 className={styles.subheading}>{t('leftOut')}</h3>
          <ul className={styles.plain}>
            {build.leftOut.map((item) => (
              <li key={item.en}>{inLocale(item, locale)}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
