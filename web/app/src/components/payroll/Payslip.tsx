'use client';

// WEB-047: one payslip, readable in Arabic or English whatever the interface language is.
import { useId, useState } from 'react';
import Link from 'next/link';
import { createTranslator } from 'next-intl';
import { Button, Card } from '../../ui';
import ar from '../../../messages/ar.json';
import en from '../../../messages/en.json';
import { dayText, figureText, periodText } from '../../reports/format';
import { runFor, type PayrollAccess } from './access';
import { employer, runs, type Component } from './fixture';
import { Blocked, Code, CodedAmount, Frame, runHref, useText } from './parts';
import styles from './Payroll.module.css';

const DOCUMENTS = { ar, en } as const;

export function Payslip({ access, runId, employeeId, initialLanguage }: { access: PayrollAccess; runId: string; employeeId: string; initialLanguage?: 'ar' | 'en' }) {
  const { t, locale, period, employee } = useText();
  const [chosen, setChosen] = useState<'ar' | 'en' | null>(initialLanguage ?? null);
  const heading = useId();
  if (!access.salaries) return <Blocked title={t('payslip.title')} message={access.view ? 'deniedSalaries' : 'denied'} />;
  const found = runs.find((r) => r.id === runId);
  const run = found ? runFor(found, access) : undefined;
  const pay = run?.lines.find((l) => l.employeeId === employeeId)?.pay;
  const person = employee(employeeId);
  if (!run || !pay || !person) return <Blocked title={t('payslip.title')} message="notFound" />;

  const lang = chosen ?? locale;
  const doc = createTranslator({ locale: lang, messages: DOCUMENTS[lang], namespace: 'payroll' });
  const figure = (v: string) => <bdi dir="ltr" className={styles.number}>{figureText(v, lang, 'latn')}</bdi>;
  const part = <K extends string>(title: string, rows: ReadonlyArray<Component<K>>, label: (k: K) => string, totalLabel: string, total: string) => (
    <table className={styles.slipTable}>
      <caption>{title}</caption>
      <tbody>
        {rows.length === 0 ? (
          <tr><th scope="row">{doc('payslip.none')}</th><td /></tr>
        ) : (
          rows.map((r) => (
            <tr key={r.key}><th scope="row">{label(r.key)}</th><td>{figure(r.amount)}</td></tr>
          ))
        )}
      </tbody>
      <tfoot>
        <tr><th scope="row">{totalLabel}</th><td>{figure(total)}</td></tr>
      </tfoot>
    </table>
  );
  const facts = [
    ['employee', <bdi key="n">{person.name[lang]}</bdi>],
    ['employeeCode', <Code key="c">{person.code}</Code>],
    ['job', <bdi key="j">{person.job[lang]}</bdi>],
    ['payDate', <span key="d">{dayText(run.payDate, lang)}</span>],
    ['nationalId', <Code key="i">{person.nationalIdMasked}</Code>],
    ['bankAccount', person.bankAccountMasked ? <Code key="b">{person.bankAccountMasked}</Code> : <span key="b">{doc('payslip.none')}</span>],
  ] as const;

  return (
    <Frame
      section="runs"
      title={t('payslip.title')}
      subtitle={<Link href={runHref(run.id)} className={styles.link}>{t('payslip.back', { period: period(run.period) })}</Link>}
      aside={
        <div role="group" aria-label={t('payslip.language')} className={styles.actions}>
          {(['ar', 'en'] as const).map((l) => (
            <Button key={l} size="sm" variant={l === lang ? 'primary' : 'secondary'} aria-pressed={l === lang} onClick={() => setChosen(l)} lang={l}>
              {t(`payslip.languages.${l}`)}
            </Button>
          ))}
        </div>
      }
    >
      <Card as="article" className={styles.slip} lang={lang} dir={lang === 'ar' ? 'rtl' : 'ltr'} aria-labelledby={heading}>
        <header className={styles.slipHead}>
          <div>
            <p className={styles.cardTitle}><bdi>{employer[lang]}</bdi></p>
            <h2 id={heading} className={`${styles.muted} ${styles.slipTitle}`}>{doc('payslip.documentTitle', { period: periodText(run.period, lang) })}</h2>
          </div>
          {run.status === 'approved' ? null : <p className={styles.draft}>{doc('payslip.notFinal')}</p>}
        </header>
        <dl className={styles.facts}>
          {facts.map(([key, value]) => (
            <div key={key}>
              <dt className={styles.muted}>{doc(`payslip.fields.${key}`)}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <div className={styles.slipParts}>
          {part(doc('payslip.earnings', { currency: run.currency }), pay.earnings, (k) => doc(`components.${k}`), doc('fields.gross'), pay.gross)}
          {part(doc('payslip.deductions', { currency: run.currency }), pay.deductions, (k) => doc(`components.${k}`), doc('fields.deductions'), pay.totalDeductions)}
        </div>
        <p className={styles.netPay}>
          <span>{doc('fields.net')}</span>
          <strong><CodedAmount lang={lang} code={run.currency} amount={figure(pay.net)} /></strong>
        </p>
        <p className={styles.muted}>{doc('payslip.sample')}</p>
      </Card>
    </Frame>
  );
}
