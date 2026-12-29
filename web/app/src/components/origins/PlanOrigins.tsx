'use client';

import Link from 'next/link';
import { useId, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, Button, Icon } from '../../ui';
import { pick } from '../../blueprint/format';
import { ORIGIN_STATUSES, type OriginRow, type Origins } from '../../blueprint/origins';
import styles from './PlanOrigins.module.css';

type Props = {
  origins: Origins | null;
  deciding?: boolean;
  /** The assumed lines wait behind their count. Off where the plan is approved: there the owner checks each of them. */
  fold?: boolean;
  /** Where a link to this list lands, with the focus. */
  headingId?: string;
};

/** Beside each line of the plan: the owner's own words, or "assumed, please confirm" (WEB-062). Quotes are plain text. */
export function PlanOrigins({ origins, deciding = false, fold = false, headingId = 'origins-h' }: Props) {
  const t = useTranslations('planOrigins');
  const live = useTranslations('blueprint.live');
  const locale = useLocale();
  const listId = useId();
  const [open, setOpen] = useState(false);
  if (!origins) return <Alert id={headingId} tabIndex={-1} tone="warning" title={t('title')}>{t('unavailable')}</Alert>;

  const label = (id: string) => (t.has(`line.${id}` as 'line.q_country') ? t(`line.${id}` as 'line.q_country') : id);
  // The service's word for the test mode of e-invoicing is not an owner's word.
  const said = (r: OriginRow) => (r.id === 'q_einvoice_environment' && r.value?.en === 'Sandbox' ? t('testMode') : pick(r.value!, locale, ''));
  const value = (r: OriginRow) => (r.value ? <bdi>{said(r)}</bdi> : r.status === 'assumed' ? t('countryUsual') : null);
  const words = (r: OriginRow) =>
    r.quote
      ? t.rich('quote', { words: r.quote, q: (c) => <bdi>{r.around?.[0]}<b className={styles.words}>{c}</b>{r.around?.[1]}</bdi> })
      : t('noWords');
  const assumes = origins.rows.some((r) => r.status === 'assumed');
  const correct = origins.canCorrect ? <>{t('correct')} <Link href="/chat/">{live('toChat')}</Link></> : null;

  return (
    <section aria-labelledby={headingId} className={styles.root}>
      <h2 id={headingId} tabIndex={-1} className={styles.title}>{t('title')}</h2>
      <p className={styles.muted}>
        {t('intro')} {deciding ? t('approving') : null} {assumes ? null : correct}
      </p>
      {ORIGIN_STATUSES.map((status) => {
        const rows = origins.rows.filter((r) => r.status === status);
        const assumed = status === 'assumed';
        const folds = assumed && fold;
        return rows.length === 0 ? null : (
          <section key={status} aria-labelledby={`origins-${status}`} className={styles.group}>
            <h3 id={`origins-${status}`} className={styles.groupTitle}>
              {assumed ? <Badge tone="warning" icon={<Icon name="warning" />}>{t('assumed')}</Badge> : t(`group.${status}`)} <span className={styles.count}>{rows.length}</span>
            </h3>
            {assumed && correct ? <p className={styles.muted}>{correct}</p> : null}
            {folds ? (
              <Button variant="secondary" className={styles.fold} aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}>
                {t('toConfirm', { count: rows.length })}
                <Icon name="chevronDown" className={styles.foldIcon} />
              </Button>
            ) : null}
            <ul role="list" id={folds ? listId : undefined} hidden={folds && !open} className={styles.rows}>
              {rows.map((r) => (
                <li key={r.id} className={styles.row}>
                  <div className={styles.line}>
                    <span className={styles.label}>{label(r.id)}</span>
                    {status === 'held' || !value(r) ? null : <span className={styles.value}>{value(r)}</span>}
                  </div>
                  {assumed ? null : <div className={styles.source}>
                    {status === 'said' || (status === 'held' && (r.quote || (r.needs !== 'vat_check' && r.needs !== 'no_vat'))) ? <p>{words(r)}</p> : null}
                    {status === 'missing' ? <p className={styles.muted}>{t('missing')}</p> : null}
                    {status === 'held' ? (
                      <p className={styles.muted}>
                        {r.needs === 'vat' ? t('needsVat') : r.needs === 'vat_check' ? t('needsVatCheck') : r.needs === 'no_vat' ? t('needsNoVat') : t('held')}{r.value ? <> {t.rich('inPlan', { value: said(r), v: (c) => <bdi>{c}</bdi> })}</> : null}
                      </p>
                    ) : null}
                  </div>}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </section>
  );
}
