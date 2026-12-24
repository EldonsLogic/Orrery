'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { cx } from '../ui/cx';
import button from '../ui/Button.module.css';
import { demoNext } from './api';

const PAGES = ['approval', 'practice'] as const;

/** The way on from a page of the judge's plan (WEB-062): the decision while there is one to make, then the practice
 * company. The service says which; nothing while it offers neither. */
export function WayOn() {
  const t = useTranslations('demo.chat.next');
  const [on, setOn] = useState<(typeof PAGES)[number]>();
  useEffect(() => {
    const abort = new AbortController();
    void demoNext(abort.signal).then((steps) => {
      if (!abort.signal.aborted) setOn(PAGES.find((p) => steps.includes(p)));
    });
    return () => abort.abort();
  }, []);
  return on ? (
    <div>
      <Link href={`/${on}/`} className={cx(button.root, button.primary, button.md)}>
        {t(on)}
      </Link>
    </div>
  ) : null;
}
