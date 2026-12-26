'use client';

// WEB-047: payroll runs, review and approval on fixtures. Approving changes this screen's own state only: nothing is
// posted, paid or filed. Every figure is shown as stored.
import { Fragment, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Alert, Badge, Button, Card, Table, TextField, type TableColumn } from '../../ui';
import { dayText, figureText } from '../../reports/format';
import { runFor, type PayrollAccess } from './access';
import { runs, type Issue, type Line, type Run, type RunStatus } from './fixture';
import { mismatches, type Mismatch } from './match';
import { Amount, Blocked, Code, Data, EmptyLine, Frame, Money, Status, payslipHref, runHref, useText } from './parts';
import styles from './Payroll.module.css';

export function RunList({ access, rows }: { access: PayrollAccess; rows: readonly Run[] }) {
  const { t, period } = useText();
  if (!access.view) return <Blocked title={t('runs.title')} message="denied" />;
  const columns: Array<TableColumn<Run>> = [
    { key: 'period', header: t('fields.period'), rowHeader: true, render: (r) => <Link href={runHref(r.id)} className={styles.link}>{period(r.period)}</Link> },
    { key: 'status', header: t('fields.status'), render: (r) => <Status status={r.status} /> },
    { key: 'market', header: t('fields.market'), render: (r) => t(`market.${r.market}`) },
    { key: 'headcount', header: t('fields.people'), numeric: true, render: (r) => <Amount value={String(r.headcount)} /> },
  ];
  if (access.salaries) columns.push({ key: 'net', header: t('fields.net'), numeric: true, render: (r) => (r.totals ? <Money value={r.totals.net} currency={r.currency} /> : null) });
  return (
    <Frame section="runs" exports={access.salaries} title={t('runs.title')} subtitle={t('sampleNotice')}>
      {access.salaries ? null : <Alert tone="info">{t('salariesHidden')}</Alert>}
      <Table caption={t('runs.title')} captionHidden columns={columns} rows={rows.map((r) => runFor(r, access))} rowKey={(r) => r.id} empty={<EmptyLine>{t('runs.empty')}</EmptyLine>} />
    </Frame>
  );
}

/** Counts carry the same Latin digits as the amounts. */
const count = (n: number, locale: string) => figureText(n, locale, 'latn');

/** A line of a run may point at an employee record that is gone: it is named as such, never left empty. */
function usePersonName() {
  const { t, locale, employee } = useText();
  return (id: string) => employee(id)?.name[locale] ?? t('approval.unknown', { id });
}

const NAMES_SHOWN = 5;

function Issues({ issues, problems }: { issues: readonly Issue[]; problems: readonly Mismatch[] }) {
  const { t, locale } = useText();
  const person = usePersonName();
  if (issues.length === 0 && problems.length === 0) return null;
  const said = (p: Mismatch) => {
    if (p.key === 'headcount') return t('issues.headcount', { stated: count(p.stated, locale), listed: count(p.listed, locale) });
    if (p.key === 'totals') return t('issues.totals', { field: t(`fields.${p.field}`), total: figureText(p.total, locale, 'latn') });
    return t(`issues.${p.key}`);
  };
  return (
    <Card as="section" className={styles.card}>
      <h2 className={styles.cardTitle}>{t('issues.title')}</h2>
      <ul className={styles.issues}>
        {problems.map((p) => (
          <li key={p.key === 'totals' ? p.field : p.key} className={styles.issue}>
            <Badge tone="danger">{t('issues.blocking')}</Badge>
            <span>{said(p)}</span>
          </li>
        ))}
        {issues.map((i) => (
          <li key={`${i.key}-${i.employeeId}`} className={styles.issue}>
            <Badge tone={i.blocking ? 'danger' : 'warning'}>{t(i.blocking ? 'issues.blocking' : 'issues.check')}</Badge>
            <span>
              <Data>{person(i.employeeId)}</Data>
              <span className={styles.muted}> · {t(`issues.${i.key}`)}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

type Step = 'idle' | 'approve' | 'return';

/** Where the list of people starts, for the link beside the approval buttons. */
const PEOPLE = 'payroll-people';

/** The human decision (ADR-0027). Local to the screen on fixtures. */
function Decision({ run, access, status, mismatched, onStatus }: { run: Run; access: PayrollAccess; status: RunStatus; mismatched: boolean; onStatus: (s: RunStatus) => void }) {
  const { t, locale, period } = useText();
  const person = usePersonName();
  const [step, setStep] = useState<Step>('idle');
  const [reason, setReason] = useState('');
  const decided = status !== run.status;
  const blocked = mismatched || run.issues.some((i) => i.blocking);
  // The button just used is gone after a decision, so focus moves to the result.
  const result = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (decided) result.current?.focus();
  }, [decided]);
  // After Cancel, focus returns to the button that opened the step.
  const approveButton = useRef<HTMLButtonElement>(null);
  const returnButton = useRef<HTMLButtonElement>(null);
  const cancelled = useRef<Step>('idle');
  useEffect(() => {
    if (step !== 'idle') return;
    if (cancelled.current === 'approve') approveButton.current?.focus();
    if (cancelled.current === 'return') returnButton.current?.focus();
  }, [step]);
  const cancel = () => {
    cancelled.current = step;
    setStep('idle');
    // A reason typed and then cancelled must not wait, ready to send, in the next opening.
    setReason('');
  };
  // Focus moves to the question, not to its answer: a key that is held down must not answer it.
  const question = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (step === 'approve') question.current?.focus();
  }, [step]);

  // What the approver is told beside the buttons: how many people, and who among them would be paid nothing or less.
  const unpaid = access.salaries ? run.lines.filter((l) => !(Number(l.pay?.net) > 0)) : [];
  const n = run.lines.length;
  // In the confirm step the warning is polite: it must not be read over the question that has just taken the focus.
  const who = (role?: 'status') => (
    <>
      <p className={styles.confirm}>
        {t.rich('approval.people', { count: n, n: count(n, locale), list: (c) => <a href={`#${PEOPLE}`} className={styles.link}>{c}</a> })}
      </p>
      {unpaid.length > 0 ? (
        <Alert tone="warning" role={role}>
          {t('approval.noPay', { count: unpaid.length, n: count(unpaid.length, locale) })}
          <ul className={styles.confirm}>
            {unpaid.slice(0, NAMES_SHOWN).map((l) => <li key={l.employeeId}><Data>{person(l.employeeId)}</Data></li>)}
          </ul>
          {unpaid.length > NAMES_SHOWN ? <a href={`#${PEOPLE}`} className={styles.link}>{t('approval.more', { n: count(unpaid.length - NAMES_SHOWN, locale) })}</a> : null}
        </Alert>
      ) : null}
    </>
  );

  let body;
  if (decided)
    body = (
      <Alert tone={status === 'approved' ? 'success' : 'info'} ref={result} tabIndex={-1}>
        {t(status === 'approved' ? 'approval.approvedNow' : 'approval.returnedNow')}
        {status === 'returned' ? <p className={styles.confirm}><bdi>{reason}</bdi></p> : null}
      </Alert>
    );
  else if (status === 'approved') body = <p className={styles.muted}>{t('approval.approvedBy', { name: run.approvedBy?.[locale] ?? '' })}</p>;
  else if (status === 'draft') body = <p className={styles.muted}>{t('approval.draft')}</p>;
  else if (status === 'returned') body = <p className={styles.muted}>{t('approval.returned')}</p>;
  else if (!access.approve) body = <p className={styles.muted}>{t('approval.ownerOnly')}</p>;
  // A run that stops matching while the question is open takes the question away.
  else if (step === 'approve' && !blocked)
    body = (
      <Fragment key="approve">
        {who('status')}
        <p ref={question} tabIndex={-1} className={styles.confirm}>{t('approval.confirm', { period: period(run.period), count: n, n: count(n, locale) })}</p>
        <div className={styles.actions}>
          {/* The question takes a click of its own: the second click of a double-click on "Approve run" can land here. */}
          <Button onClick={(e) => { if (e.detail < 2) onStatus('approved'); }}>{t('approval.confirmApprove')}</Button>
          <Button variant="ghost" onClick={cancel}>{t('approval.cancel')}</Button>
        </div>
      </Fragment>
    );
  else if (step === 'return')
    body = (
      <Fragment key="return">
        <TextField className={styles.reason} autoFocus required requiredMark={t('approval.required')} label={t('approval.reason')} value={reason} onChange={(e) => setReason(e.target.value)} />
        <div className={styles.actions}>
          {/* A click of its own, like the approval: not the second click of a double-click. */}
          <Button variant="secondary" disabled={reason.trim() === ''} onClick={(e) => { if (e.detail < 2) onStatus('returned'); }}>{t('approval.sendBack')}</Button>
          <Button variant="ghost" onClick={cancel}>{t('approval.cancel')}</Button>
        </div>
      </Fragment>
    );
  else
    body = (
      <Fragment key="idle">
        {blocked ? <p className={styles.muted}>{t('approval.blocked')}</p> : null}
        {who()}
        <div className={styles.actions}>
          <Button ref={approveButton} disabled={blocked} onClick={() => setStep('approve')}>{t('approval.approve')}</Button>
          <Button ref={returnButton} variant="secondary" onClick={() => setStep('return')}>{t('approval.sendBack')}</Button>
        </div>
      </Fragment>
    );

  return (
    <Card as="section" className={styles.card}>
      <h2 className={styles.cardTitle}>{t('approval.title')}</h2>
      <p className={styles.muted}>{t('approval.preparedBy', { name: run.preparedBy[locale] })}</p>
      {body}
    </Card>
  );
}

export function RunRecord({ access, id, rows = runs }: { access: PayrollAccess; id: string; rows?: readonly Run[] }) {
  const { t, locale, period, employee } = useText();
  const found = rows.find((r) => r.id === id);
  const [status, setStatus] = useState<RunStatus | null>(null);
  if (!access.view) return <Blocked title={t('runs.record')} message="denied" />;
  if (!found) return <Blocked title={t('runs.record')} message="notFound" />;
  const run = runFor(found, access);
  const shown = status ?? run.status;
  // Without salary access there are no amounts to compare, and that caller cannot approve.
  const problems = access.salaries && shown === 'awaiting_approval' ? mismatches(run) : [];
  const name = (id: string) => employee(id)?.name[locale] ?? t('approval.unknown', { id });
  // Without pay there is no payslip: its page would only say that the record was not found.
  const payslipLink = (l: Line) =>
    l.pay ? <Link href={payslipHref(run.id, l.employeeId)} className={styles.link} aria-label={t('payslip.open', { name: name(l.employeeId) })}>{t('payslip.view')}</Link> : null;
  const columns: Array<TableColumn<Line>> = [
    {
      key: 'employee', header: t('fields.employee'), rowHeader: true, wrap: true,
      render: (l) => {
        const e = employee(l.employeeId);
        return (
          <>
            <span className={styles.person}>
              <Data>{name(l.employeeId)}</Data>
              <span className={styles.unit}><Code>{e?.code}</Code> · <Data>{e?.job[locale]}</Data></span>
            </span>
            {/* On a phone the other columns stand here, under the name, so net pay needs no sideways scroll. */}
            {access.salaries ? (
              <div className={styles.phoneOnly}>
                {l.pay ? (
                  <dl className={styles.pay}>
                    {([['gross', l.pay.gross], ['deductions', l.pay.totalDeductions], ['net', l.pay.net]] as const).map(([key, value]) => (
                      <div key={key} className={styles.payRow}>
                        <dt>{t(`fields.${key}`)}</dt>
                        <dd><Amount value={value} /></dd>
                      </div>
                    ))}
                  </dl>
                ) : <p className={styles.muted}>{t('runs.noPay')}</p>}
                {payslipLink(l)}
              </div>
            ) : null}
          </>
        );
      },
    },
  ];
  if (access.salaries) {
    columns.push(
      { key: 'gross', header: t('fields.gross'), numeric: true, className: styles.wide, render: (l) => (l.pay ? <Amount value={l.pay.gross} /> : null) },
      { key: 'deductions', header: t('fields.deductions'), numeric: true, className: styles.wide, render: (l) => (l.pay ? <Amount value={l.pay.totalDeductions} /> : null) },
      { key: 'net', header: t('fields.net'), numeric: true, className: styles.wide, render: (l) => (l.pay ? <Amount value={l.pay.net} /> : null) },
      { key: 'payslip', header: t('fields.payslip'), className: styles.wide, render: payslipLink },
    );
  }
  return (
    <Frame
      section="runs"
      exports={access.salaries}
      title={t('runs.heading', { market: t(`market.${run.market}`), period: period(run.period) })}
      subtitle={<><Code>{run.code}</Code> · {t('runs.payDate', { date: dayText(run.payDate, locale) })}</>}
      aside={<Status status={shown} />}
    >
      <p className={styles.muted}>{t('sampleNotice')}</p>
      {access.salaries ? null : <Alert tone="info">{t('salariesHidden')}</Alert>}
      {run.totals ? (
        <dl className={styles.stats}>
          {([['gross', run.totals.gross], ['deductions', run.totals.deductions], ['net', run.totals.net]] as const).map(([key, value]) => (
            <div key={key} className={styles.stat}>
              <dt className={styles.muted}>{t(`fields.${key}`)}</dt>
              <dd className={styles.statValue}><Money value={value} currency={run.currency} /></dd>
            </div>
          ))}
        </dl>
      ) : null}
      <Issues issues={run.issues} problems={problems} />
      {/* The decision stands with the totals and the warnings; every person follows below it. */}
      <Decision run={run} access={access} status={shown} mismatched={problems.length > 0} onStatus={setStatus} />
      <div id={PEOPLE} className={styles.people} tabIndex={-1}>
        <Table
          className={styles.lines}
          caption={access.salaries ? t('runs.linesIn', { currency: run.currency }) : t('runs.lines')}
          columns={columns}
          rows={run.lines}
          rowKey={(l) => l.employeeId}
          empty={<EmptyLine>{t('runs.noPeople')}</EmptyLine>}
        />
      </div>
    </Frame>
  );
}
