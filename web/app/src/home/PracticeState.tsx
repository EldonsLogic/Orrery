'use client';

// WEB-062: what a page shows in place of the practice company's figures: loading, or why there are none.
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useLocale, useTranslations } from 'next-intl';
import type { Locale } from '../i18n';
import { Alert, Button, Spinner } from '../ui';
import type { Refusal } from '../demo/company';
import { readFigures, type Figures } from './practice';

export function usePracticeFigures(on: boolean) {
  const [state, setState] = useState<{ kind: 'loading' } | { kind: 'ready'; data: Figures } | Refusal>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!on) return;
    const abort = new AbortController();
    setState({ kind: 'loading' });
    readFigures(abort.signal).then((answer) => {
      if (!abort.signal.aborted) setState(answer);
    });
    return () => abort.abort();
  }, [on, attempt]);
  return { state, retry: () => setAttempt((n) => n + 1) };
}

export function PracticeState({ state, retry }: { state: { kind: 'loading' } | Refusal; retry: () => void }) {
  const t = useTranslations('practiceHome');
  const busy = useTranslations('practice');
  const locale = useLocale() as Locale;
  useEffect(() => {
    if (state.kind === 'signedOut') window.location.replace('/demo/');
  }, [state.kind]);
  if (state.kind === 'loading' || state.kind === 'signedOut') {
    return (
      <p role="status" data-page-state={state.kind === 'loading' ? 'loading' : 'signed-out'}>
        <Spinner /> {t('loading')}
      </p>
    );
  }
  if (state.kind === 'notApproved') {
    return (
      <Alert tone="info" title={t('notApproved')}>
        <span hidden data-page-state="error" />
        <p>
          <Link href="/approval/">{t('toApproval')}</Link>
        </p>
      </Alert>
    );
  }
  const again = (
    <Button variant="secondary" onClick={retry}>
      {t('retry')}
    </Button>
  );
  if (state.kind === 'refused') {
    return (
      <Alert tone="warning" title={state.again ? busy('busy') : t('refused')}>
        <span hidden data-page-state="error" />
        <p>{state.message[locale]}</p>
        {state.again ? again : (
          <p>
            <Link href="/chat/">{t('back')}</Link>
          </p>
        )}
      </Alert>
    );
  }
  return (
    <Alert tone="danger" title={t('failed')}>
      <span hidden data-page-state="error" />
      <p>{t('failedBody')}</p>
      {again}
    </Alert>
  );
}
