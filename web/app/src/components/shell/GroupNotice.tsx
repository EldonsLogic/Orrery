'use client';

import { useTranslations } from 'next-intl';
import { usePathname } from 'next/navigation';
import { demoPageOf } from '../../lib/demoPages';
import styles from './Shell.module.css';

/**
 * The online judge demo (WEB-062): one line under the demo notice that says whose data the page shows. A page of the
 * judge's own plan has none.
 */
export function GroupNotice() {
  const t = useTranslations('shell.group.notice');
  const group = demoPageOf(usePathname() ?? '')?.group;
  return !group || group === 'plan' ? null : <p className={styles.groupNotice}>{t(group)}</p>;
}
