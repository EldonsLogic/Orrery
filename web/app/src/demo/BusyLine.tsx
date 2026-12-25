'use client';

import { useSyncExternalStore } from 'react';
import { useTranslations } from 'next-intl';
import { Icon } from '../ui';
import { busyNow, watchBusy } from './patient';
import styles from './Demo.module.css';

/** While the service is busy and a page asks it again by itself. Always there, so that a screen reader hears the words come. */
export function BusyLine() {
  const t = useTranslations('demo');
  const busy = useSyncExternalStore(watchBusy, busyNow, () => false);
  return (
    <div role="status" className={styles.busy}>
      {busy ? (
        <>
          <Icon name="statusWaiting" size="sm" /> {t('busy')}
        </>
      ) : null}
    </div>
  );
}
