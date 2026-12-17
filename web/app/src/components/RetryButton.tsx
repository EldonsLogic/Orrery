'use client';

import { useTranslations } from 'next-intl';
import { Button } from '../ui';
import { useCooldown } from '../lib/liveData';

/**
 * The retry button after a failed read. After a rate limit it waits out the Retry-After, so the limit is not hammered.
 * The wait is announced once (a status line that holds the same text for the whole wait); the ticking seconds sit in a
 * timer with aria-live off, so a screen reader is not interrupted every second. The button label never changes.
 * The catalogue under `ns` needs state.retry, state.retryWait and state.retryIn.
 */
export function RetryButton(props: { ns: 'reports' | 'departments'; wait?: number; onClick: () => void; className?: string }) {
  const t = useTranslations(props.ns);
  const left = useCooldown(props.wait);
  return (
    <>
      {props.wait && left > 0 ? <p role="status" className={props.className}>{t('state.retryWait', { n: props.wait })}</p> : null}
      {left > 0 ? <p role="timer" aria-live="off" className={props.className}>{t('state.retryIn', { n: left })}</p> : null}
      <Button variant="secondary" disabled={left > 0} onClick={props.onClick}>{t('state.retry')}</Button>
    </>
  );
}
