import { useLocale, useTranslations } from 'next-intl';
import type { Cell } from '../../records/listModel';
import type { Money } from '../../records/types';
import { groupDigits } from '../../records/detailModel';
import { dayText, isDay } from '../../reports/format';
import { StatusBadge } from './StatusBadge';
import { LangText } from '../../ui/LangText';
import styles from './Records.module.css';

/**
 * An amount: the currency code as a muted label, then the grouped figure in tabular digits; one left-to-right isolate.
 * So an English reader meets the code first and an Arabic reader the figure first (docs/brand/11-v1.1-additions.md, amount field).
 */
export function MoneyText({ money, className }: { money: Money; className?: string }) {
  return (
    <bdi dir="ltr" className={className ? `${styles.money} ${className}` : styles.money}>
      <span className={styles.currency}>{money.currency}</span> <span className={styles.figure}>{groupDigits(money.value)}</span>
    </bdi>
  );
}

/** A stored day in words, like on every other page. Anything that is not a plain day stays as it is stored. */
export function DayText({ value }: { value: string }) {
  const locale = useLocale();
  return isDay(value) ? <time dateTime={value}><bdi>{dayText(value, locale)}</bdi></time> : <bdi dir="ltr">{value}</bdi>;
}

function YesNo({ value }: { value: string }) {
  const t = useTranslations('records.form');
  return value ? <>{t(value === 'true' ? 'yes' : 'no')}</> : null;
}

/** A cell's content. `plain` drops links (inside a card that is itself a link). */
export function CellView({ cell, plain = false }: { cell: Cell | undefined; plain?: boolean }) {
  if (!cell) return null;
  if (cell.kind === 'status') return cell.text ? <StatusBadge label={cell.text} tone={cell.tone} /> : null;
  if (cell.kind === 'money' && cell.money) return <MoneyText money={cell.money} />;
  if (cell.kind === 'number') return <bdi dir="ltr" className={styles.num}>{groupDigits(cell.text)}</bdi>;
  if (cell.kind === 'date') return <span className={styles.date}><DayText value={cell.text} /></span>;
  if (cell.kind === 'boolean') return <YesNo value={cell.text} />;
  if (cell.kind === 'link' && cell.href && !plain) return <a className={styles.cellLink} href={cell.href}><LangText text={cell.text} /></a>;
  return <LangText text={cell.text} />;
}
