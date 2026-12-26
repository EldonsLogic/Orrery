'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Button, Card, Select, TextField } from '../ui';
import { joinList, pick } from '../blueprint/format';
import type { LiveServices } from '../lib/live';
import { TRY_KINDS, tryOrder, type TryAnswer, type TryError, type TryKind, type TryRole } from './tryOrder';
import styles from '../components/approval/Approval.module.css';

const isolate = (v: string) => `\u2068${v}\u2069`; // an amount or a name keeps its own direction inside a sentence
/** The lines of the plan an answer rests on: the limit, and who approves when somebody has to. */
const LINES = {
  sales_order: ['q_sales_order_threshold', 'q_sales_approver'], discount: ['q_discount_threshold', 'q_sales_approver'], purchase_order: ['q_po_threshold'],
} as const;

/** The owner types an order amount or a discount and sees who must approve it (WEB-062). Shown only on an approved plan:
 * as a part of the approval page, or with `page` as a page of its own, which then has the only heading and links to the plan. */
export function TryPlan({ services, page = false }: { services: LiveServices; page?: boolean }) {
  const t = useTranslations('ownerApproval.try');
  const tu = useTranslations('ownerApproval.ui');
  const to = useTranslations('planOrigins');
  const locale = useLocale();
  const [kind, setKind] = useState<TryKind>('sales_order');
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TryAnswer | TryError | null>(null);
  const name = (n: { en: string; ar: string }) => isolate(locale === 'ar' ? n.ar : n.en);
  const role = (r: TryRole) => (r.id === undefined ? name(r) : `${name(r)} (${tu('itemId')}: ${isolate(r.id)})`);
  const amount = (r: TryAnswer, v: string) => isolate(r.kind === 'discount' ? `${v}%` : r.currency ? `${r.currency}\u00a0${v}` : v); // the currency never wraps away from its number
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setResult(await tryOrder(services, kind, typed));
    setBusy(false);
  };
  const wrong = result === 'amount' || result === 'percent' ? result : null; // the typed number has to change
  // The button is off while the host answers and loses the focus: give it back, or go to the number that has to change.
  const field = useRef<HTMLInputElement>(null);
  const send = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const lost = !document.activeElement || document.activeElement === document.body;
    if (result !== null && !busy && lost) (wrong ? field : send).current?.focus();
  }, [result, busy, wrong]);
  const shown = result !== null && typeof result === 'object' ? result : null;
  // The lines of the plan behind this answer that did not come from the visitor's words, or not yet as they said them.
  const behind = (status: 'assumed' | 'held') => shown && shown.rules.length > 0
    ? LINES[shown.kind].filter((id) => id !== 'q_sales_approver' || shown.steps.length > 0).flatMap((id) => shown.origins.rows.filter((r) => r.id === id && r.status === status)) : [];
  const usual = behind('assumed');
  const held = behind('held');
  const Title = page ? 'h1' : 'h2';
  const lineName = (id: string) => to(`line.${id}` as 'line.q_po_threshold');
  return (
    <Card as="section" className={styles.next} aria-labelledby="try-plan-title">
      <Title id="try-plan-title" className={page ? styles.title : styles.sectionTitle}>{t('title')}</Title>
      <p>{t('intro')}</p>
      <form className={styles.fields} onSubmit={(e) => void submit(e)} noValidate>
        <Select
          label={t('kind.label')}
          disabled={busy}
          value={kind}
          onChange={(e) => {
            setKind(TRY_KINDS.find((k) => k === e.target.value) ?? 'sales_order');
            setTyped('');
            setResult(null);
          }}
        >
          {TRY_KINDS.map((k) => <option key={k} value={k}>{t(`kind.${k}`)}</option>)}
        </Select>
        <TextField
          ref={field}
          label={t(`field.${kind}`)}
          hint={t(`hint.${kind}`)}
          error={wrong ? t(`error.${wrong}`) : undefined}
          numeric
          readOnly={busy}
          autoComplete="off"
          maxLength={24}
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value);
            setResult(null); // an answer never stands beside another number
          }}
        />
        <Button ref={send} type="submit" loading={busy}>{t('submit')}</Button>
      </form>
      {typeof result === 'string' && !wrong ? <Alert tone="danger">{t(`error.${result}`)}</Alert> : null}
      <div role="status" className={styles.fields}>
        {shown && shown.rules.length === 0 ? <p>{t(`none.${shown.kind}`)}</p> : null}
        {shown && shown.rules.length > 0 ? (
          <>
            <p>{shown.steps.length > 0 ? t(`needed.${shown.kind}`, { amount: amount(shown, shown.amount), steps: shown.steps.length }) : t(`free.${shown.kind}`, { amount: amount(shown, shown.amount) })}</p>
            {shown.steps.length > 0 ? (
              <ol className={styles.list}>
                {shown.steps.map((s, i) => (
                  <li key={i}>
                    <strong>{role(s.role)}</strong>
                    {s.then && s.hours !== null ? <>. {t('passes', { hours: s.hours, role: role(s.then) })}</> : null}
                  </li>
                ))}
              </ol>
            ) : null}
            <p className={styles.muted}>
              {shown.limit ? <>{t('limit', { limit: amount(shown, shown.limit) })} </> : null}
              {t.rich('rule', { rules: joinList(shown.rules.map(name), locale), link: (c) => <Link href={`${page ? '/approval/' : ''}#oa-kind-approval`} className={styles.jump}>{c}</Link> })}
            </p>
            {usual.length > 0 ? (
              <>
                <p className={styles.muted}>{t('assumed', { count: usual.length })}</p>
                <ul className={styles.list}>
                  {usual.map((r) => <li key={r.id}>{lineName(r.id)}: <bdi>{pick(r.value ?? { en: '', ar: '' }, locale, '')}</bdi></li>)}
                </ul>
                {shown.origins.canCorrect ? <p className={styles.muted}>{t('change', { count: usual.length })}</p> : null}
              </>
            ) : null}
            {held.length > 0 ? (
              <>
                <p>{t('held')}</p>
                <ul className={styles.list}>
                  {held.map((r) => <li key={r.id}>{r.quote ? t('heldLine', { line: lineName(r.id), quote: isolate(r.quote) }) : `${lineName(r.id)}.`}{r.value ? ` ${t('heldUses', { value: isolate(pick(r.value, locale, '')) })}` : null}</li>)}
                </ul>
              </>
            ) : null}
          </>
        ) : null}
        {shown?.kind === 'discount' ? <p>{t('discountOnly')}</p> : null}
      </div>
      <p className={styles.muted}>{t('notBuilt')}</p>
    </Card>
  );
}
