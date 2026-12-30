'use client';

// Pieces shared by the payroll screens. Display only.
import type { ReactNode } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { Alert, Badge, type BadgeTone } from '../../ui';
import { figureText, periodText } from '../../reports/format';
import { employees, type Currency, type RunStatus } from './fixture';
import styles from './Payroll.module.css';

export type Section = 'runs' | 'exports';

const TONES: Record<RunStatus, BadgeTone> = { draft: 'neutral', awaiting_approval: 'warning', approved: 'success', returned: 'danger' };

export function useText() {
  const locale = useLocale() as 'ar' | 'en';
  const t = useTranslations('payroll');
  return {
    t,
    locale,
    employee: (id: string) => employees.find((e) => e.id === id),
    period: (p: string) => periodText(p, locale),
  };
}

export const runHref = (id: string) => `/payroll/runs/${id}/`;
export const payslipHref = (run: string, employee: string) => `/payroll/runs/${run}/payslips/${employee}/`;

/** Tenant data is isolated so it never reorders the text around it. */
export const Data = ({ children }: { children: ReactNode }) => <bdi>{children}</bdi>;
export const Code = ({ children }: { children: ReactNode }) => <bdi dir="ltr" className={styles.number}>{children}</bdi>;

/** A stored amount. The currency sits in the column header or label, so figures align. */
export function Amount({ value }: { value: string }) {
  const { locale } = useText();
  return <bdi dir="ltr" className={styles.number}>{figureText(value, locale, 'latn')}</bdi>;
}

/** The currency code stands before the number in English and after it in Arabic (brand spec, amount field). */
export function CodedAmount({ lang, code, amount }: { lang: 'ar' | 'en'; code: Currency; amount: ReactNode }) {
  const unit = <bdi dir="ltr" className={styles.unit}>{code}</bdi>;
  return lang === 'en' ? <>{unit} {amount}</> : <>{amount} {unit}</>;
}

/** A stored amount with its currency code, for totals. */
export function Money({ value, currency }: { value: string; currency: Currency }) {
  const { locale } = useText();
  return (
    <span className={styles.number}>
      <CodedAmount lang={locale} code={currency} amount={<Amount value={value} />} />
    </span>
  );
}

export function Status({ status }: { status: RunStatus }) {
  const { t } = useText();
  return <Badge tone={TONES[status]}>{t(`status.${status}`)}</Badge>;
}

/** The sentence of an empty table. The shared cell has no padding of its own. */
export const EmptyLine = ({ children }: { children: ReactNode }) => <p className={styles.emptyLine}>{children}</p>;

/** Denied and not-found keep a page heading; it never names a record. */
export function Blocked({ title, message }: { title: string; message: 'denied' | 'deniedSalaries' | 'notFound' }) {
  const { t } = useText();
  return (
    <div className={styles.page}>
      <h1 className={styles.title}>{title}</h1>
      <Alert tone="warning"><span hidden data-page-state={message === 'notFound' ? 'not-found' : 'error'} />{t(message)}</Alert>
    </div>
  );
}

export function Frame({ section, title, subtitle, aside, exports = true, children }: { exports?: boolean; section: Section; title: ReactNode; subtitle: ReactNode; aside?: ReactNode; children: ReactNode }) {
  const { t } = useText();
  return (
    <div className={styles.page}>
      <nav aria-label={t('nav.label')} className={styles.tabs}>
        {([['runs', '/payroll/'], ['exports', '/payroll/exports/']] as const).filter(([id]) => exports || id !== 'exports').map(([id, href]) => (
          <Link key={id} href={href} className={styles.tab} aria-current={id === section ? 'page' : undefined}>
            {t(`nav.${id}`)}
          </Link>
        ))}
      </nav>
      <header className={styles.head}>
        <div className={styles.headText}>
          <h1 className={styles.title}>{title}</h1>
          <p className={styles.muted}>{subtitle}</p>
        </div>
        {aside}
      </header>
      {children}
    </div>
  );
}
