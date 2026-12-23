'use client';

import { useTranslations } from 'next-intl';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { demoPageOf } from '../../lib/demoPages';
import styles from './Shell.module.css';

/**
 * The online judge demo (WEB-062): one line under the demo notice that says whose data the page shows. A page of the
 * judge's own plan has none. The staff console has its own line and the way back, since it has no menu of the product.
 */
export function GroupNotice() {
  const t = useTranslations('shell.group');
  const page = demoPageOf(usePathname() ?? '');
  if (!page?.group || page.group === 'plan') return null;
  const console = page.path === 'console';
  return (
    <p className={styles.groupNotice}>
      <span>{t(`notice.${console ? 'console' : page.group}`)}</span>
      {console ? (
        <Link href="/chat/" className={styles.groupBack}>
          {t('back')}
        </Link>
      ) : null}
    </p>
  );
}
