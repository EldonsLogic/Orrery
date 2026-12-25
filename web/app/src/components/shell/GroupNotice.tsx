'use client';

import { Suspense, useEffect, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { usePathname, useSearchParams } from 'next/navigation';
import { readName, type Text } from '../../demo/company';
import type { Locale } from '../../i18n';
import { demoPageOf, saysItself } from '../../lib/demoPages';
import styles from './Shell.module.css';

/**
 * The online judge demo (WEB-062): one line under the demo notice that says whose data the page shows. A page of the
 * judge's own plan has none. A page of the practice company begins it with the name on the approved plan. Where the page
 * says itself that its data is made up, the line is short, so that each page says it exactly once. That no real system has been
 * built stands above every page of the practice company (ADR-0141 item 7).
 */
export function GroupNotice() {
  return <Suspense><Line /></Suspense>; // the address after `?` is known in the browser only
}

function Line() {
  const t = useTranslations('shell.group.notice');
  const locale = useLocale() as Locale;
  const path = usePathname() ?? '';
  const group = demoPageOf(path)?.group;
  const oneType = !!useSearchParams()?.has('type'); // the list of one kind of record, on the page of all kinds
  const [name, setName] = useState<Text | null | undefined>(); // undefined: not answered yet; null: no approved plan
  useEffect(() => {
    if (group !== 'practice') return;
    const abort = new AbortController();
    void readName(abort.signal).then((answer) => {
      if (!abort.signal.aborted) setName(answer.kind === 'ready' ? answer.data : null);
    });
    return () => abort.abort();
  }, [group, path]); // a plan approved since then may have another name
  if (!group || group === 'plan') return null;
  const short = saysItself(path) && !oneType && (group !== 'practice' || name !== null);
  return (
    <p className={styles.groupNotice}>
      <span>
        {group === 'practice' && name ? (
          <>
            <strong><bdi>{name[locale]}</bdi></strong>{' · '}
          </>
        ) : null}
        {t(short ? `short.${group}` : group)}
      </span>
    </p>
  );
}
