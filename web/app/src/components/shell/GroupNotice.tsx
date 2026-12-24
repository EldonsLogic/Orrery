'use client';

import { useEffect, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { usePathname } from 'next/navigation';
import { readName, type Text } from '../../demo/company';
import type { Locale } from '../../i18n';
import { demoPageOf } from '../../lib/demoPages';
import styles from './Shell.module.css';

/**
 * The online judge demo (WEB-062): one line under the demo notice that says whose data the page shows. A page of the
 * judge's own plan has none. A page of the practice company begins it with the name on the approved plan.
 */
export function GroupNotice() {
  const t = useTranslations('shell.group.notice');
  const locale = useLocale() as Locale;
  const path = usePathname() ?? '';
  const group = demoPageOf(path)?.group;
  const [name, setName] = useState<Text | null>(null);
  useEffect(() => {
    if (group !== 'practice') return;
    const abort = new AbortController();
    void readName(abort.signal).then((answer) => {
      if (!abort.signal.aborted) setName(answer.kind === 'ready' ? answer.data : null);
    });
    return () => abort.abort();
  }, [group, path]); // a plan approved since then may have another name
  if (!group || group === 'plan') return null;
  return (
    <p className={styles.groupNotice}>
      <span>
        {group === 'practice' && name ? (
          <>
            <strong><bdi>{name[locale]}</bdi></strong>{' · '}
          </>
        ) : null}
        {t(group)}
      </span>
    </p>
  );
}
