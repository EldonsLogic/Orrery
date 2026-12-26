import { useLocale, useTranslations } from 'next-intl';
import type { Text } from './port';
import styles from './Practice.module.css';
import { inLocale } from './words';

/** Whose records these are, in the service's words. The line above every page says it (GroupNotice), so it shows here only when the two differ. */
export function CompanyLine({ company }: { company: Text }) {
  const above = useTranslations('shell.group.notice')('practice');
  const said = inLocale(company, useLocale());
  return said === above ? null : <p className={styles.note}>{said}</p>;
}
