'use client';

import { useState, type FormEvent } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { Button, Card, TextField } from '../ui';
import type { LiveServices } from '../lib/live';
import { tryOrder, type TryAnswer, type TryError } from './tryOrder';
import styles from '../components/approval/Approval.module.css';

const isolate = (v: string) => `\u2068${v}\u2069`; // an amount or a name keeps its own direction inside a sentence

/** The owner types an order amount and sees who must approve it (WEB-062). Shown only on an approved plan. */
export function TryPlan({ services }: { services: LiveServices }) {
  const t = useTranslations('ownerApproval.try');
  const locale = useLocale();
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TryAnswer | TryError | null>(null);
  const name = (n: { en: string; ar: string }) => isolate(locale === 'ar' ? n.ar : n.en);
  const money = (r: TryAnswer, v: string) => isolate(r.currency ? `${r.currency} ${v}` : v);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setResult(await tryOrder(services, amount));
    setBusy(false);
  };
  const shown = result !== null && typeof result === 'object' ? result : null;
  return (
    <Card as="section" className={styles.next} aria-labelledby="try-plan-title">
      <h2 id="try-plan-title" className={styles.sectionTitle}>{t('title')}</h2>
      <p>{t('intro')}</p>
      <form className={styles.fields} onSubmit={(e) => void submit(e)} noValidate>
        <TextField
          label={t('field')}
          hint={t('hint')}
          error={typeof result === 'string' ? t(`error.${result}`) : undefined}
          numeric
          autoComplete="off"
          maxLength={24}
          value={amount}
          onChange={(e) => {
            setAmount(e.target.value);
            setResult(null); // an answer never stands beside another amount
          }}
        />
        <Button type="submit" loading={busy}>{t('submit')}</Button>
      </form>
      <div role="status">
        {shown ? (
          <>
            <p>{t(shown.steps.length > 0 ? 'needed' : 'free', { amount: money(shown, shown.amount) })}</p>
            {shown.steps.length > 0 ? (
              <ol className={styles.list}>
                {shown.steps.map((s, i) => (
                  <li key={i}>
                    <strong>{name(s.role)}</strong>
                    {s.then && s.hours !== null ? <> {t('passes', { hours: s.hours, role: name(s.then) })}</> : null}
                  </li>
                ))}
              </ol>
            ) : null}
            {shown.limit ? <p className={styles.muted}>{t('limit', { limit: money(shown, shown.limit) })}</p> : null}
          </>
        ) : null}
      </div>
      <p className={styles.muted}>{t('notBuilt')}</p>
    </Card>
  );
}
