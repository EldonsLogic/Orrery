'use client';

// WEB-047: salary-file and form screens. The payroll service builds every file (ADR-0080); these screens preview the
// stored figures of an approved run and write nothing.
import Link from 'next/link';
import { Alert, Button, Card, Table, type TableColumn } from '../../ui';
import { exportRun, runFor, type PayrollAccess } from './access';
import { type Line, type Market, type Run } from './fixture';
import { Amount, Blocked, Code, Data, EmptyLine, Frame, runHref, useText } from './parts';
import styles from './Payroll.module.css';

const EXPORTS = [
  { id: 'qatarWps', href: '/payroll/exports/qatar-wps/' },
  { id: 'egyptForms', href: '/payroll/exports/egypt-forms/' },
  { id: 'saudiMudad', href: '/payroll/exports/saudi-mudad/' },
  { id: 'uaeWps', href: '/payroll/exports/uae-wps/' },
] as const;

export function ExportIndex({ access }: { access: PayrollAccess }) {
  const { t } = useText();
  if (!access.salaries) return <Blocked title={t('exports.title')} message={access.view ? 'deniedSalaries' : 'denied'} />;
  return (
    <Frame section="exports" title={t('exports.title')} subtitle={t('exports.subtitle')}>
      <ul className={styles.tiles}>
        {EXPORTS.map((x) => (
          <li key={x.id}>
            <Card as="article" className={styles.tile}>
              <h2 className={styles.cardTitle}>
                <Link href={x.href} className={styles.tileLink}>{t(`exports.${x.id}.title`)}</Link>
              </h2>
              <p className={styles.muted}>{t(`exports.${x.id}.body`)}</p>
            </Card>
          </li>
        ))}
      </ul>
    </Frame>
  );
}

/** Shared frame of one export: which run feeds it, and why nothing can be downloaded yet. */
function useExport(access: PayrollAccess, rows: readonly Run[], market: Market) {
  const found = exportRun(rows, market);
  const newer = rows.filter((r) => r.market === market && found && r.period > found.period).sort((a, b) => b.period.localeCompare(a.period))[0];
  return { run: found ? runFor(found, access) : undefined, newer };
}

function Source({ run, newer }: { run: Run; newer?: Run }) {
  const { t, period } = useText();
  return (
    <>
      <p className={styles.muted}>{t('sampleNotice')}</p>
      <p className={styles.muted}>
        {t('exports.source', { period: period(run.period) })} <Link href={runHref(run.id)} className={styles.link}><Code>{run.code}</Code></Link>
      </p>
      {newer ? <Alert tone="info">{t('exports.newer', { period: period(newer.period) })}</Alert> : null}
    </>
  );
}

function Download({ label }: { label: string }) {
  const { t } = useText();
  return (
    <div className={styles.download}>
      <Button disabled>{label}</Button>
      <p className={styles.muted}>{t('exports.notConnected')}</p>
    </div>
  );
}

function usePersonColumn(): TableColumn<Line> {
  const { t, locale, employee } = useText();
  return { key: 'employee', header: t('fields.employee'), rowHeader: true, wrap: true, render: (l) => <Data>{employee(l.employeeId)?.name[locale]}</Data> };
}

export function QatarWps({ access, rows }: { access: PayrollAccess; rows: readonly Run[] }) {
  const { t, employee } = useText();
  const person = usePersonColumn();
  const { run, newer } = useExport(access, rows, 'qa');
  const title = t('exports.qatarWps.title');
  if (!access.salaries) return <Blocked title={title} message={access.view ? 'deniedSalaries' : 'denied'} />;
  return (
    <Frame section="exports" title={title} subtitle={t('exports.qatarWps.body')}>
      {!run ? (
        <Alert tone="info">{t('exports.noRun')}</Alert>
      ) : (
        <>
          <Source run={run} newer={newer} />
          <Alert tone="info">{t('exports.qatarWps.layout')}</Alert>
          <Table
            caption={t('exports.preview', { currency: run.currency })}
            columns={[
              person,
              { key: 'id', header: t('exports.fields.qid'), render: (l: Line) => <Code>{employee(l.employeeId)?.nationalIdMasked}</Code> },
              { key: 'account', header: t('exports.fields.account'), render: (l: Line) => <Code>{employee(l.employeeId)?.bankAccountMasked}</Code> },
              { key: 'net', header: t('fields.net'), numeric: true, render: (l: Line) => (l.pay ? <Amount value={l.pay.net} /> : null) },
            ]}
            rows={run.lines}
            rowKey={(l) => l.employeeId}
            empty={<EmptyLine>{t('runs.noPeople')}</EmptyLine>}
          />
          <Download label={t('exports.qatarWps.download')} />
        </>
      )}
    </Frame>
  );
}

export function EgyptForms({ access, rows }: { access: PayrollAccess; rows: readonly Run[] }) {
  const { t, employee } = useText();
  const person = usePersonColumn();
  const { run, newer } = useExport(access, rows, 'eg');
  const title = t('exports.egyptForms.title');
  if (!access.salaries) return <Blocked title={title} message={access.view ? 'deniedSalaries' : 'denied'} />;
  const amount = (key: 'insurableWage' | 'employerInsurance' | 'taxableWage') => (l: Line) => (l.pay?.[key] ? <Amount value={l.pay[key]} /> : null);
  const deduction = (key: 'socialInsurance' | 'salaryTax') => (l: Line) => {
    const found = l.pay?.deductions.find((d) => d.key === key);
    return found ? <Amount value={found.amount} /> : null;
  };
  return (
    <Frame section="exports" title={title} subtitle={t('exports.egyptForms.body')}>
      {!run ? (
        <Alert tone="info">{t('exports.noRun')}</Alert>
      ) : (
        <>
          <Source run={run} newer={newer} />
          <Alert tone="info">{t('exports.egyptForms.layout')}</Alert>
          <section className={styles.form} aria-labelledby="eg-insurance">
            <h2 id="eg-insurance" className={styles.cardTitle}>{t('exports.egyptForms.insurance')}</h2>
            <Table
              caption={t('exports.preview', { currency: run.currency })}
              columns={[
                person,
                { key: 'number', header: t('exports.fields.insuranceNumber'), render: (l: Line) => <Code>{employee(l.employeeId)?.insuranceNumberMasked}</Code> },
                { key: 'wage', header: t('exports.fields.insurableWage'), numeric: true, render: amount('insurableWage') },
                { key: 'share', header: t('exports.fields.employeeShare'), numeric: true, render: deduction('socialInsurance') },
                { key: 'employer', header: t('exports.fields.employerShare'), numeric: true, render: amount('employerInsurance') },
              ]}
              rows={run.lines}
              rowKey={(l) => l.employeeId}
              empty={<EmptyLine>{t('runs.noPeople')}</EmptyLine>}
            />
            <Download label={t('exports.egyptForms.downloadInsurance')} />
          </section>
          <section className={styles.form} aria-labelledby="eg-tax">
            <h2 id="eg-tax" className={styles.cardTitle}>{t('exports.egyptForms.tax')}</h2>
            <Table
              caption={t('exports.preview', { currency: run.currency })}
              columns={[
                person,
                { key: 'id', header: t('exports.fields.nationalId'), render: (l: Line) => <Code>{employee(l.employeeId)?.nationalIdMasked}</Code> },
                { key: 'taxable', header: t('exports.fields.taxableWage'), numeric: true, render: amount('taxableWage') },
                { key: 'tax', header: t('exports.fields.tax'), numeric: true, render: deduction('salaryTax') },
              ]}
              rows={run.lines}
              rowKey={(l) => l.employeeId}
              empty={<EmptyLine>{t('runs.noPeople')}</EmptyLine>}
            />
            <Download label={t('exports.egyptForms.downloadTax')} />
          </section>
        </>
      )}
    </Frame>
  );
}

/**
 * Saudi and UAE wage files. Neither official layout is confirmed (docs/research/cmp-001-reverification.md, K13 and U10),
 * so the preview holds only who is paid and the stored net pay, and names no column of the file.
 */
function WageFile({ access, rows, market, id }: { access: PayrollAccess; rows: readonly Run[]; market: Market; id: 'saudiMudad' | 'uaeWps' }) {
  const { t } = useText();
  const person = usePersonColumn();
  const { run, newer } = useExport(access, rows, market);
  const title = t(`exports.${id}.title`);
  if (!access.salaries) return <Blocked title={title} message={access.view ? 'deniedSalaries' : 'denied'} />;
  return (
    <Frame section="exports" title={title} subtitle={t(`exports.${id}.body`)}>
      {!run ? (
        <Alert tone="info">{t('exports.noRun')}</Alert>
      ) : (
        <>
          <Source run={run} newer={newer} />
          <Alert tone="info">{t(`exports.${id}.layout`)}</Alert>
          <Table
            caption={t('exports.preview', { currency: run.currency })}
            columns={[person, { key: 'net', header: t('fields.net'), numeric: true, render: (l: Line) => (l.pay ? <Amount value={l.pay.net} /> : null) }]}
            rows={run.lines}
            rowKey={(l) => l.employeeId}
            empty={<EmptyLine>{t('runs.noPeople')}</EmptyLine>}
          />
          <Download label={t(`exports.${id}.download`)} />
        </>
      )}
    </Frame>
  );
}

export const SaudiMudad = (props: { access: PayrollAccess; rows: readonly Run[] }) => <WageFile {...props} market="sa" id="saudiMudad" />;
export const UaeWps = (props: { access: PayrollAccess; rows: readonly Run[] }) => <WageFile {...props} market="ae" id="uaeWps" />;
