'use client';

import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Icon } from '../../ui';
import { pick } from '../../blueprint/format';
import { ORIGIN_STATUSES, type OriginRow, type Origins } from '../../blueprint/origins';
import styles from './PlanOrigins.module.css';

/** Beside each line of the plan: the owner's own words, or "assumed, please confirm" (WEB-062). Quotes are plain text. */
export function PlanOrigins({ origins, deciding = false, headingId = 'origins-h' }: { origins: Origins | null; deciding?: boolean; /** Where a link to this list lands, with the focus. */ headingId?: string }) {
  const t = useTranslations('planOrigins');
  const locale = useLocale();
  if (!origins) return <Alert id={headingId} tabIndex={-1} tone="warning" title={t('title')}>{t('unavailable')}</Alert>;

  const label = (id: string) => (t.has(`line.${id}` as 'line.q_country') ? t(`line.${id}` as 'line.q_country') : id);
  const value = (r: OriginRow) => (r.value ? <bdi>{pick(r.value, locale, '')}</bdi> : r.status === 'assumed' ? t('countryUsual') : null);
  const words = (r: OriginRow) =>
    r.quote
      ? t.rich('quote', { words: r.quote, q: (c) => <bdi>{r.around?.[0]}<b className={styles.words}>{c}</b>{r.around?.[1]}</bdi> })
      : t('noWords');

  return (
    <section aria-labelledby={headingId} className={styles.root}>
      <h2 id={headingId} tabIndex={-1} className={styles.title}>{t('title')}</h2>
      <p className={styles.muted}>
        {t('intro')} {deciding ? t('approving') : null} {origins.canCorrect ? t('correct') : null}
      </p>
      {ORIGIN_STATUSES.map((status) => {
        const rows = origins.rows.filter((r) => r.status === status);
        return rows.length === 0 ? null : (
          <section key={status} aria-labelledby={`origins-${status}`} className={styles.group}>
            <h3 id={`origins-${status}`} className={styles.groupTitle}>
              {t(`group.${status}`)} <span className={styles.count}>{rows.length}</span>
            </h3>
            <ul role="list" className={styles.rows}>
              {rows.map((r) => (
                <li key={r.id} className={styles.row}>
                  <div className={styles.line}>
                    <span className={styles.label}>{label(r.id)}</span>
                    {status === 'held' || !value(r) ? null : <span className={styles.value}>{value(r)}</span>}
                  </div>
                  <div className={styles.source}>
                    {status === 'said' || (status === 'held' && (r.quote || (r.needs !== 'vat_check' && r.needs !== 'no_vat'))) ? <p>{words(r)}</p> : null}
                    {status === 'assumed' ? <Badge tone="warning" icon={<Icon name="warning" />}>{t('assumed')}</Badge> : null}
                    {status === 'missing' ? <p className={styles.muted}>{t('missing')}</p> : null}
                    {status === 'held' ? (
                      <p className={styles.muted}>
                        {r.needs === 'vat' ? t('needsVat') : r.needs === 'vat_check' ? t('needsVatCheck') : r.needs === 'no_vat' ? t('needsNoVat') : t('held')}{r.value ? <> {t.rich('inPlan', { value: pick(r.value, locale, ''), v: (c) => <bdi>{c}</bdi> })}</> : null}
                      </p>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </section>
  );
}
