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
 * built stands above every page of the practice company (ADR-0141 item 7). A page that nobody has listed gets the careful line
 * of the sample pages.
 */
export function GroupNotice() {
  return <Suspense><Line /></Suspense>; // the address after `?` is known in the browser only
}

function Line() {
  const t = useTranslations('shell.group.notice');
  const locale = useLocale() as Locale;
  const path = usePathname() ?? '';
  const page = demoPageOf(path);
  const group = page ? page.group : 'more';
  const practice = group === 'practice';
  const oneType = !!useSearchParams()?.has('type'); // the list of one kind of record, on the page of all kinds
  const [name, setName] = useState<Text | 'noPlan' | null>(); // undefined: not answered yet; null: no answer to use
  useEffect(() => {
    if (!practice) return;
    const abort = new AbortController();
    void readName(abort.signal).then((answer) => {
      if (!abort.signal.aborted) setName(answer.kind === 'ready' ? answer.data : answer.kind === 'notApproved' ? 'noPlan' : null);
    });
    return () => abort.abort();
  }, [practice, path]); // a plan approved since then may have another name
  if (!group || group === 'plan') return null;
  // Without an approved plan a page of the practice company shows no records, so the line speaks of none.
  const short = (practice && name === 'noPlan') || (saysItself(path) && !oneType && !(practice && name === null));
  return (
    <p className={styles.groupNotice}>
      <span>
        {practice && name && name !== 'noPlan' ? (
          <>
            <strong><bdi>{name[locale]}</bdi></strong>{' · '}
          </>
        ) : null}
        {t(short ? `short.${group}` : group)}
      </span>
    </p>
  );
}
