'use client';

// WEB-062: what Home, Reports and Departments of the practice company draw from the newer parts of its figures: the tables,
// what waits beside a figure, the links to other pages, and the line in place of a part that cannot be read.
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import { demoPageOf } from '../../lib/demoPages';
import { PHONE_QUERY, useMedia } from '../../lib/useMedia';
import { dayText, figureText } from '../../reports/format';
import type { ColumnId, PracticeTable, Read, Tables } from '../../home/practiceParts';
import { Alert, Icon, Table } from '../../ui';
import { cx } from '../../ui/cx';
import departments from '../departments/Departments.module.css';
import styles from './PracticeParts.module.css';

/** In place of a part of the answer that cannot be read: never a half table, never a zero. */
export function BrokenPart() {
  const t = useTranslations('practiceHome');
  return (
    <Alert tone="danger" title={t('partFailed')}>
      {t('partFailedBody')}
    </Alert>
  );
}

/** Under a figure: what it counts, and what still waits for a person beside it. */
export function Beside({ amount, currency }: { amount: string | undefined; currency: string | null }) {
  const t = useTranslations('practiceHome');
  const locale = useLocale();
  if (amount === undefined) return null;
  return (
    <span className={styles.beside}>
      <span>{t('entered')}</span>
      <span className={styles.wait}>
        <Icon name="statusWaiting" /> <bdi dir="ltr">{currency} {figureText(amount, locale, 'latn')}</bdi> {t('kpis.waiting')}
      </span>
    </span>
  );
}

// The single figures of the made-up stock and cash; the value of stock is the one that is said to hold no VAT.
const STOCK_VALUE = 'inventory.stock_value';
const MADE_UP = [STOCK_VALUE, 'inventory.items_in_stock', 'inventory.low_stock_items', 'finance.cash_position'];

/** Under one stock or cash figure: that it is made up. */
export function MadeUp({ metric, vat }: { metric: string; vat: boolean }) {
  const t = useTranslations('practiceHome');
  if (!MADE_UP.includes(metric)) return null;
  return (
    <span className={styles.beside}>
      {vat && metric === STOCK_VALUE ? <span>{t('figureBeforeVat')}</span> : null}
      <span>{t('madeUp')}</span>
    </span>
  );
}

/** Links to other pages of the demo; a page this build does not have is left out. */
export function GoTo({ to }: { to: ReadonlyArray<readonly [href: string, label: string]> }) {
  const t = useTranslations('practiceHome.go');
  const there = to.filter(([href]) => demoPageOf(href)?.ready);
  if (!there.length) return null;
  return (
    <nav className={cx(departments.section, styles.goTo)} aria-label={t('title')}>
      <h2 className={departments.subTitle}>{t('title')}</h2>
      <ul className={departments.actions}>
        {there.map(([href, label]) => (
          <li key={href}>
            <Link className={departments.link} href={href}>
              {t(label)}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

const NAMED: ReadonlyArray<ColumnId> = ['warehouse', 'item', 'customer', 'supplier', 'branch', 'what', 'party'];
// The column that names a row, where the first one repeats down the table.
const MAIN: Partial<Record<PracticeTable['id'], ColumnId>> = { by_warehouse: 'item', by_invoice: 'document', orders: 'document', money_moves: 'what' };

type Props = { found: Read<Tables>; currency: string; vat: boolean; asOf: string };

/** The tables of one report or department, each with what has to be said beside it. */
export function PracticeTables({ found, currency, vat, asOf }: Props) {
  if (found === undefined) return null;
  if (found === 'broken') return <BrokenPart />;
  return (
    <>
      {found.tables.map((table) => (
        <One key={table.id} table={table} names={found.names} currency={currency} vat={vat} asOf={asOf} />
      ))}
    </>
  );
}

function One({ table, names, currency, vat, asOf }: { table: PracticeTable; names: Tables['names']; currency: string; vat: boolean; asOf: string }) {
  const t = useTranslations('practiceHome');
  const locale = useLocale() as 'en' | 'ar';
  const has = (id: ColumnId) => table.columns.some((c) => c.id === id);
  // On a phone the amount of an unpaid invoice stands before its due date, so it is seen without scrolling sideways. The
  // columns themselves move, so a screen reader reads them in the order they are seen.
  const phone = useMedia(PHONE_QUERY);
  const columns = table.columns.map((c, n) => ({ ...c, n }));
  if (phone && table.id === 'by_invoice') {
    const due = columns.findIndex((c) => c.id === 'due');
    const owed = columns.findIndex((c) => c.id === 'owed');
    if (due >= 0 && owed > due) columns.splice(due, 0, ...columns.splice(owed, 1));
  }
  const title = t(`tables.${table.id === 'by_customer' && has('owed') ? 'owedByCustomer' : table.id}`);
  const alone = Object.values(table.alone ?? {});
  // Deliveries and receipts that follow two different rules are not summed up in one sentence.
  const invoiced = alone.length > 0 && !alone.some(Boolean); // goods count with their invoice, so it is said once
  const goods = invoiced ? t('goodsInvoiced') : alone.length && alone.every(Boolean) ? t('goodsAlone') : '';
  const notes = [
    table.id === 'by_warehouse' && table.madeUp ? [t('stockMadeUp'), goods, invoiced ? '' : t('invoiceCounts')].filter(Boolean).join(' ') : null,
    has('to_deliver') ? t('toDeliver') : null,
    table.id === 'orders' ? t('ordersAll') : null,
    table.id === 'money_moves' && table.madeUp ? t('cashMadeUp') : null,
    vat && (has('sales') || has('waiting') || has('value')) ? t('beforeVat') : null,
    vat && (has('amount') || has('owed')) ? t('withVat') : null,
    has('days_left') || has('days_late') ? t('daysFrom', { date: dayText(asOf, locale) }) : null,
  ].filter(Boolean);
  const text = (unit: string, v: string | number | null) => {
    if (v === null) return null;
    if (unit === 'name') return <bdi>{names[v as string]![locale]}</bdi>;
    if (unit === 'day') return dayText(v as string, locale);
    if (unit === 'state') return t(`states.${v}`);
    return <bdi dir="ltr">{unit === 'text' ? v : figureText(v, locale, 'latn')}</bdi>;
  };
  return (
    // The title stands outside the part that scrolls, so a phone shows all of it. Off: a picked report is not read out whole.
    <div className={styles.table} aria-live="off">
      <h2 className={departments.subTitle}>{title}</h2>
      <Table
        className={cx(table.rows.length > 12 && styles.long)}
        captionHidden
        caption={title}
        columns={columns.map((c) => ({
          key: c.id,
          header: c.unit === 'money' ? t('inCurrency', { name: t(`columns.${c.id}`), currency }) : t(`columns.${c.id}`),
          numeric: c.unit === 'money' || c.unit === 'count',
          rowHeader: c.id === (MAIN[table.id] ?? table.columns[0]!.id),
          wrap: NAMED.includes(c.id),
          className: NAMED.includes(c.id) ? styles.named : undefined,
          render: (row: { cells: PracticeTable['rows'][number] }) => text(c.unit, row.cells[c.n]!),
        }))}
        rows={table.rows.map((cells) => ({ cells }))}
        rowKey={(_, i) => i}
      />
      {notes.map((note) => (
        <p key={note} className={styles.note}>
          {note}
        </p>
      ))}
    </div>
  );
}
