'use client';

import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { AuthShell } from '../components/auth/AuthShell';
import auth from '../components/auth/Auth.module.css';
import { onlineDemo } from '../lib/live';
import { forgetVisit } from '../records/planData';
import { Alert, Button, Stack, TextField } from '../ui';
import { demoSession, demoSignIn, type SignInError } from './api';

/** The judges' sign-in page (ADR-0141). Renders nothing in every other build. */
export function DemoSignIn({ brand }: { brand: ReactNode }) {
  const t = useTranslations('demo');
  const enabled = onlineDemo();
  const [ready, setReady] = useState(false); // until then the form cannot be sent, so never natively
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<SignInError | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    void demoSession(abort.signal).then((s) => {
      if (abort.signal.aborted) return;
      if (s?.signedIn) window.location.replace('/chat/');
      else if (s?.ended) setError('ended');
      else {
        if (!s) setError('generic');
        setReady(true);
      }
    });
    return () => abort.abort();
  }, [enabled]);
  useEffect(() => {
    if (error === 'ended') forgetVisit();
  }, [error]);
  if (!enabled) return null;
  if (error === 'ended') {
    return (
      <AuthShell title={t('signIn.ended.title')} brand={brand}>
        <p className={auth.intro} role="status">
          {t.rich('signIn.ended.text', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}
        </p>
      </AuthShell>
    );
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const passcode = String(new FormData(e.currentTarget).get('passcode') ?? '');
    setBusy(true);
    const failed = await demoSignIn(passcode);
    if (!failed) {
      forgetVisit(); // what somebody typed in this tab before a session that ran out is not for the next person
      return window.location.replace('/chat/'); // so Back never shows this page with the passcode in it
    }
    setError(failed);
    setBusy(false);
  }

  return (
    <AuthShell title={t('signIn.title')} brand={brand}>
      <p className={auth.intro}>{t('signIn.intro')}</p>
      <form className={auth.form} method="post" action="/demo/" onSubmit={(e) => void submit(e)}>
        <Stack gap={2}>
          <p className={auth.intro}>
            {t('notice')} {t('signIn.agree')}
          </p>
          <p className={auth.intro}>{t.rich('help', { mail: (c) => <a href="mailto:hello@seshna.com" dir="ltr">{c}</a> })}</p>
          {error ? (
            <Alert tone="danger" title={t('signIn.errorTitle')}>
              {t(`signIn.error.${error}`)}
            </Alert>
          ) : null}
          <TextField name="passcode" type="password" label={t('signIn.passcode')} hint={t('signIn.passcodeHint')} autoComplete="current-password" required disabled={!ready} dir="ltr" />
          <Button type="submit" size="lg" loading={busy} disabled={!ready}>
            {busy ? t('signIn.submitting') : t('signIn.submit')}
          </Button>
        </Stack>
      </form>
    </AuthShell>
  );
}
