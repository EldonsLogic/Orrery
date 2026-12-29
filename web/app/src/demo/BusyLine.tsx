'use client';

import { useSyncExternalStore } from 'react';
import { useTranslations } from 'next-intl';
import { Icon } from '../ui';
import { busyNow, watchBusy } from './patient';
import styles from './Demo.module.css';

/** While the service is busy and a page asks it again by itself. Always there, so that a screen reader hears the words come. */
export function BusyLine() {
  const t = useTranslations('demo');
  const waiting = useSyncExternalStore(watchBusy, busyNow, () => null);
  return (
    <div role="status" className={styles.busy}>
      {waiting ? (
        <>
          <Icon name="statusWaiting" size="sm" /> {t(waiting)}
        </>
      ) : null}
    </div>
  );
}
